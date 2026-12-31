"""Task 3 - Curate + Summarize (Google Gemini).

One Gemini API call turns the normalized raw-story array into the final
structured edition: dedupe, section, rank, cap, summarize (house voice), and
flag tag + sensitivity.

When deterministic Following seeds are supplied, the same call also writes a
summary for each *already selected* followed article. The model never chooses,
ranks, removes, relinks, or reorders that set; authoritative Voice/article
metadata is joined back after the call and missing model prose degrades to
source metadata rather than dropping the item.

Before the model boundary, deterministic recall protection keeps a small number
of Canada-national and known major-event candidates inside the existing bounded
input. Active matched major-event records receive one transient model-only
priority field so the single editor call can distinguish deliberate recall
protection from ordinary candidates. The normalized story and final edition
schemas remain unchanged.

An incident-level crime significance gate (see crime.py) works at the same three
boundaries without a second model call: isolated local crime incidents are
demoted and capped inside the same bounded input, incident records carry one
transient model-only significance note, and an incident with no established
civic significance cannot hold Front Page or lead a section afterwards.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time
from collections import defaultdict

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from . import canada, config, crime, toronto
from .editorial_integrity import restore_source_metadata
from .editorial_incident_guard import enforce_incident_source_boundary
from .editorial_fact_guard import enforce_source_claims
from .editorial_provenance import current as evidence_current, safely as evidence_safely
from .normalize import curation_view
from .opinion import (
    build_following_cards,
    curation_following_view,
    suppress_opinion_duplicates,
)

log = logging.getLogger("the-daily.curate")

_RETRY_CODES = {429, 500, 503}

_FOLLOWING_INSTRUCTION = """

FOLLOWING OVERRIDE FOR THIS REQUEST
The user content is an object with two arrays: `stories` and `following`.

- `stories` is the ordinary editorial pool. Apply all normal dedupe, section,
  ranking, caps, summarization and sensitivity rules to this array only.
- `following` is NOT an editorial candidate pool. Every item has already been
  deterministically selected because the reader explicitly follows its author.
  You have no authority to drop, rank, reorder, substitute, merge, relink or
  move these records into an ordinary section.
- Write prose only from the metadata supplied. Do not invent an argument that
  the headline/description does not support. Summarize the writer's argument as
  their argument, not as the newspaper's own position.
- Return exactly one top-level `following` result for every input Following key.
  Preserve each `key` byte-for-byte. The build will restore all authoritative
  author, publication, image, URL, paywall and identity metadata itself.
- A Following summary should normally be 2 to 3 concise sentences, roughly
  40 to 70 words. `sub` is an optional one-sentence standfirst or null.
- Set `sensitivity` true when the piece is centrally about war, violent crime,
  court proceedings on violent crime, death, or disaster; otherwise false.

For this request the output schema is the ordinary `sections` object plus:
"following": [
  {
    "key": "exact input key",
    "sub": "optional standfirst or null",
    "summary": "faithful concise summary",
    "sensitivity": false
  }
]

Return ONLY the JSON object.
"""


def _client() -> genai.Client:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY (or GOOGLE_API_KEY) not set")
    # Always name the API version. google-genai 3.x changed its own default from
    # v1beta to v1, and v1 refused the system instruction from 6 November to
    # 1 December 2026 (#110). An SDK upgrade must not make that choice again.
    return genai.Client(
        api_key=key,
        http_options=types.HttpOptions(api_version=config.CURATE_API_VERSION),
    )


def _is_api_version_error(exc: Exception) -> bool:
    """True only for the #110 rejection: 400, instruction refused by this version."""
    return (
        getattr(exc, "code", None) == 400
        and "developer instruction is not enabled for api version" in str(exc).lower()
    )


def _other_api_version(version: str) -> str:
    return "v1" if version == "v1beta" else "v1beta"


def _warn_if_substituted(response: object, model: str) -> None:
    """Say so in the build log when the provider answers with another model."""
    served = str(getattr(response, "model_version", None) or "").removeprefix("models/")
    if served and served != model:
        log.warning(
            "MODEL SUBSTITUTED: requested %s but the provider answered with %s",
            model,
            served,
        )


def _system_instruction(today: dt.date, include_following: bool) -> str:
    instruction = (
        config.build_curate_system_prompt(today)
        + canada.editorial_instruction(today)
        + crime.editorial_instruction()
    )
    if include_following:
        instruction += _FOLLOWING_INSTRUCTION
    return instruction


def _gen_config(
    today: dt.date, model: str | None = None, *, include_following: bool = False
) -> types.GenerateContentConfig:
    m = model if model is not None else config.CURATE_MODEL
    system_instruction = _system_instruction(today, include_following)
    kwargs: dict = dict(
        system_instruction=system_instruction,
        response_mime_type="application/json",
        max_output_tokens=config.CURATE_MAX_TOKENS,
        temperature=0.3,
    )
    if "2.5" in m:
        kwargs["thinking_config"] = types.ThinkingConfig(
            thinking_budget=config.CURATE_THINKING_BUDGET
        )
    return types.GenerateContentConfig(**kwargs)


def _generate(
    client: genai.Client,
    contents: str,
    today: dt.date,
    retries: int = 3,
    *,
    include_following: bool = False,
    exhausted: set[str] | None = None,
):
    """generate_content with transient backoff and a labelled degraded fallback.

    ``exhausted`` is shared across the calls of one build: a model that already
    ran out of retries on a transient error is not retried again by the
    JSON-reinforcement call.

    The fallback model is tried only after the primary exhausts its retries on a
    transient provider error (429/500/503); any other API error is raised as is.

    One exception: if the API version itself refuses the system instruction
    (#110), the same request is sent once more on the other version, and the rest
    of this call stays there. That switch does not use up a transient retry.
    """
    models_to_try = [config.CURATE_MODEL]
    fallback = config.CURATE_FALLBACK_MODEL
    if fallback and fallback != config.CURATE_MODEL:
        models_to_try.append(fallback)
    exhausted = exhausted if exhausted is not None else set()
    models_to_try = [m for m in models_to_try if m not in exhausted] or models_to_try

    last: Exception | None = None
    recorder = evidence_current()
    switched_version: str | None = None
    for model in models_to_try:
        cfg = _gen_config(today, model, include_following=include_following)
        if switched_version:
            cfg.http_options = types.HttpOptions(api_version=switched_version)
        instruction = _system_instruction(today, include_following)
        if recorder is not None:
            evidence_safely(recorder.record_prompt, model, instruction, has_following=include_following)
        attempt = 0
        while attempt <= retries:
            started = time.monotonic()
            try:
                response = client.models.generate_content(
                    model=model, contents=contents, config=cfg
                )
                if recorder is not None:
                    evidence_safely(recorder.record_attempt, model=model, attempt=attempt,
                                    duration_ms=round((time.monotonic() - started) * 1000),
                                    response=response)
                _warn_if_substituted(response, model)
                return response
            except genai_errors.APIError as exc:
                if recorder is not None:
                    evidence_safely(recorder.record_attempt, model=model, attempt=attempt,
                                    duration_ms=round((time.monotonic() - started) * 1000),
                                    code=getattr(exc, "code", None), outcome="api_error")
                code = getattr(exc, "code", None)
                if switched_version is None and _is_api_version_error(exc):
                    switched_version = _other_api_version(config.CURATE_API_VERSION)
                    cfg.http_options = types.HttpOptions(api_version=switched_version)
                    log.warning(
                        "Gemini API version %s refused the system instruction; "
                        "retrying once on %s",
                        config.CURATE_API_VERSION,
                        switched_version,
                    )
                    continue
                if code in _RETRY_CODES and attempt < retries:
                    wait = min(60, 5 * (2 ** attempt))
                    log.warning("Gemini %s on %s; retrying in %ss", code, model, wait)
                    time.sleep(wait)
                    last = exc
                    attempt += 1
                    continue
                last = exc
                if code not in _RETRY_CODES or model == models_to_try[-1]:
                    raise
                exhausted.add(model)
                log.warning(
                    "Gemini %s on %s after %d attempts; DEGRADED edition: falling back to %s",
                    code,
                    model,
                    retries + 1,
                    models_to_try[-1],
                )
                break
            except Exception:
                if recorder is not None:
                    evidence_safely(recorder.record_attempt, model=model, attempt=attempt,
                                    duration_ms=round((time.monotonic() - started) * 1000),
                                    outcome="unexpected_error")
                raise

    raise last  # type: ignore[misc]


def _curation_view(stories: list[dict], today: dt.date) -> list[dict]:
    """Normal seven-field model view plus rare transient editorial markers.

    Markers are the active-event priority and, for incident-level crime only,
    the civic-significance note. Both are model-only and never reach the edition.
    """
    editorial = curation_view(stories)
    for source, item in zip(stories, editorial):
        priority = canada.editorial_priority(source, today)
        if priority:
            item["editorial_priority"] = priority
        significance = crime.model_marker(source)
        if significance:
            item["crime_significance"] = significance
    return editorial


def _call(
    client: genai.Client,
    stories: list[dict],
    today: dt.date,
    reinforce: bool = False,
    *,
    following: list[dict] | None = None,
    exhausted: set[str] | None = None,
) -> dict:
    editorial = _curation_view(stories, today)
    if following:
        payload: object = {
            "stories": editorial,
            "following": curation_following_view(following),
        }
    else:
        payload = editorial
    user_content = json.dumps(payload, ensure_ascii=False)
    if reinforce:
        user_content = "Return ONLY valid JSON matching the schema.\n\n" + user_content
    resp = _generate(
        client,
        user_content,
        today,
        include_following=bool(following),
        exhausted=exhausted,
    )
    text = resp.text
    recorder = evidence_current()
    if not text:
        if recorder is not None:
            evidence_safely(recorder.record_parse, "empty_response")
        reason = resp.candidates[0].finish_reason if resp.candidates else None
        raise RuntimeError(f"Empty curation response (finish_reason={reason})")
    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        if recorder is not None:
            evidence_safely(recorder.record_parse, "invalid_json")
        raise
    if recorder is not None:
        evidence_safely(recorder.record_parse, "valid_json")
    return result


def _story_identity(story: dict) -> str:
    """Exact article identity used only to avoid wasting bounded input slots."""
    canonical = str(story.get("canonical_url") or "").strip()
    if canonical:
        return f"url:{canonical}"
    link = str(story.get("link") or "").strip()
    if link:
        return f"link:{link}"
    return ""


def _dedupe_exact_articles(stories: list[dict]) -> list[dict]:
    """Collapse exact canonical duplicates before bounded input selection."""
    out: list[dict] = []
    seen: set[str] = set()
    for story in stories:
        marker = _story_identity(story)
        if marker and marker in seen:
            continue
        if marker:
            seen.add(marker)
        out.append(story)
    return out


def _round_robin(stories: list[dict], total: int) -> list[dict]:
    """Existing section-hint balancing, kept as the baseline selection rule."""
    buckets: dict[str, list[dict]] = defaultdict(list)
    for story in stories:
        buckets[story.get("section_hint", "world")].append(story)

    pools = list(buckets.values())
    out: list[dict] = []
    while len(out) < total and any(pools):
        progressed = False
        for pool in pools:
            if pool:
                out.append(pool.pop(0))
                progressed = True
                if len(out) >= total:
                    break
        if not progressed:
            break
    return out


def _unique_priority(
    stories: list[dict], predicate, limit: int, already: set[int] | None = None
) -> list[dict]:
    """Take a few priority candidates without duplicate canonical identities."""
    if limit <= 0:
        return []
    already = already or set()
    out: list[dict] = []
    seen_markers: set[str] = set()
    for story in stories:
        if id(story) in already or not predicate(story):
            continue
        marker = _story_identity(story)
        if marker and marker in seen_markers:
            continue
        if marker:
            seen_markers.add(marker)
        out.append(story)
        if len(out) >= limit:
            break
    return out


def _trim_input(
    stories: list[dict],
    total: int = config.CURATE_MAX_INPUT,
    *,
    today: dt.date | None = None,
) -> list[dict]:
    """Bound model input while protecting Canada-national and major-event recall.

    Start with the long-standing section-balanced selection. Then ensure a few
    active scheduled-event and Canada-national candidates survive by replacing
    only non-priority tail items. The total input bound never grows and quiet
    days reserve nothing.

    Local crime incidents with no established civic significance are capped and
    moved behind ordinary candidates first, so they can neither crowd out other
    news nor become protected recall.
    """
    if total <= 0:
        return []
    today = today or dt.date.today()
    unique, crime_withheld = crime.bound_unsupported_incidents(
        _dedupe_exact_articles(stories)
    )
    baseline = _round_robin(unique, min(total, len(unique)))

    event_raw = [story for story in unique if canada.matching_major_event_ids(story, today)]
    canada_raw = [story for story in unique if canada.qualifies_canada_priority(story)]

    event_reserved = _unique_priority(
        event_raw,
        lambda _story: True,
        min(canada.MAJOR_EVENT_CURATE_RESERVE, total),
    )
    reserved_ids = {id(story) for story in event_reserved}
    canada_reserved = _unique_priority(
        canada_raw,
        lambda _story: True,
        min(canada.CANADA_CURATE_RESERVE, max(0, total - len(event_reserved))),
        already=reserved_ids,
    )
    reserved = event_reserved + canada_reserved
    reserved_ids.update(id(story) for story in canada_reserved)

    selected = list(baseline)
    selected_ids = {id(story) for story in selected}
    for priority_story in reserved:
        if id(priority_story) in selected_ids:
            continue
        if len(selected) < total:
            selected.append(priority_story)
            selected_ids.add(id(priority_story))
            continue

        victim_index = next(
            (
                index
                for index in range(len(selected) - 1, -1, -1)
                if id(selected[index]) not in reserved_ids
            ),
            None,
        )
        if victim_index is None:
            break
        selected_ids.discard(id(selected[victim_index]))
        selected[victim_index] = priority_story
        selected_ids.add(id(priority_story))

    post_canada = sum(1 for story in selected if canada.qualifies_canada_priority(story))
    post_event = sum(
        1 for story in selected if canada.matching_major_event_ids(story, today)
    )
    log.info(
        "curation recall canada=%d/%d major_event=%d/%d selected=%d/%d "
        "crime_incidents_withheld=%d",
        post_canada,
        len(canada_raw),
        post_event,
        len(event_raw),
        len(selected),
        len(unique),
        crime_withheld,
    )
    return selected


def _normalize_edition(raw: dict) -> list[dict]:
    """Enforce section order, caps, exactly one lead, and lead-only analysis."""
    by_id = {s.get("id"): s for s in raw.get("sections", [])}
    out: list[dict] = []
    for spec in config.SECTIONS:
        section = by_id.get(spec["id"])
        if not section or not section.get("stories"):
            continue
        stories = section["stories"][: spec["cap"]]
        seen_lead = False
        for story in stories:
            if story.get("lead") and not seen_lead:
                seen_lead = True
                story["lead"] = True
            else:
                story["lead"] = False
        if stories and not seen_lead:
            stories[0]["lead"] = True
        for story in stories:
            analysis = (story.get("analysis") or "").strip() if story.get("lead") else ""
            story["analysis"] = analysis or None
        out.append({"id": spec["id"], "label": spec["label"], "stories": stories})
    return out


def _ensure_opinion_section(sections: list[dict]) -> list[dict]:
    """Keep deterministic Following reachable even if editorial Opinion is empty.

    The normal edition omits empty model sections. Once Following exists,
    however, Opinion is also the navigation home of deterministic reader-picked
    work and may no longer disappear because the editorial half happened to
    return zero stories. Insert an empty ordinary Opinion section in canonical
    section order so the renderer can show Following plus a quiet empty
    Today's Opinion state.
    """
    if any(section.get("id") == "opinion" for section in sections):
        return sections

    spec_by_id = {spec["id"]: spec for spec in config.SECTIONS}
    opinion_spec = spec_by_id["opinion"]
    order = {spec["id"]: index for index, spec in enumerate(config.SECTIONS)}
    opinion_rank = order["opinion"]
    insert_at = len(sections)
    for index, section in enumerate(sections):
        if order.get(section.get("id"), len(order)) > opinion_rank:
            insert_at = index
            break
    sections.insert(
        insert_at,
        {"id": "opinion", "label": opinion_spec["label"], "stories": []},
    )
    return sections


def _guard_toronto_section(
    sections: list[dict], pool: list[dict], today: dt.date
) -> list[dict]:
    """Keep off-city stories out of Toronto and never publish without it (toronto.py).

    Re-normalizing afterwards re-applies caps and the exactly-one-lead rule to
    sections the guard touched; it is idempotent for the rest.
    """
    guarded, _stats = toronto.enforce_toronto_section(sections, pool, today)
    out = _normalize_edition({"sections": guarded})
    if not any(section["id"] == toronto.TORONTO_SECTION_ID for section in out):
        # No Toronto candidate at all: keep the (empty) tab rather than drop it.
        toronto.place_section(out, {"id": toronto.TORONTO_SECTION_ID, "label": "Toronto", "stories": []})
    return out


def _log_major_event_coverage(
    sections: list[dict], input_stories: list[dict], today: dt.date
) -> None:
    for event_id, status in canada.final_event_coverage(sections, input_stories, today).items():
        sections_text = ",".join(status["sections"]) if status["sections"] else "none"
        log.info(
            "major-event final id=%s input=%d selected=%d sections=%s",
            event_id,
            status["input"],
            status["selected"],
            sections_text,
        )


def curate(
    stories: list[dict],
    weather: dict | None = None,
    today: dt.date | None = None,
    *,
    following: list[dict] | None = None,
) -> dict:
    """Raw normalized stories -> finished edition, optionally with Following."""
    today = today or dt.date.today()
    client = _client()
    eligible = stories
    stories = _trim_input(stories, today=today)
    recorder = evidence_current()
    if recorder is not None:
        evidence_safely(recorder.record_trim, eligible, stories, today)
    following = list(following or [])
    exhausted: set[str] = set()
    try:
        raw = _call(client, stories, today, following=following, exhausted=exhausted)
    except json.JSONDecodeError:
        log.warning("First curate parse failed; retrying with reinforcement")
        raw = _call(client, stories, today, reinforce=True, following=following, exhausted=exhausted)

    demoted = crime.enforce_placement(raw.get("sections", []), stories)
    if demoted:
        log.info("crime gate: %d unsupported incident(s) kept off Front Page/lead", demoted)
    sections = _normalize_edition(raw)
    # The model selects/composes, but it cannot author source URLs or clocks.
    # Only the actual post-trim curation input may supply this metadata.
    restore_source_metadata(sections, stories, today)
    # Conservative source-bound incident guard runs before political fact checks.
    enforce_incident_source_boundary(sections, stories)
    # Only withhold proven contradictions from the *same* source record;
    # missing metadata must never be treated as contrary evidence.
    enforce_source_claims(sections, stories, today)
    sections = _guard_toronto_section(sections, eligible, today)
    _log_major_event_coverage(sections, stories, today)
    if following:
        _ensure_opinion_section(sections)

    edition = {
        "date": today.strftime("%A, %B %-d, %Y"),
        "weather": weather or {},
        "sections": sections,
    }

    if following:
        edition["following"] = build_following_cards(
            following, raw.get("following"), today=today
        )
        removed = suppress_opinion_duplicates(edition, following)
        if removed:
            log.info(
                "following: suppressed %d duplicate ordinary Opinion card(s) after curation",
                removed,
            )
    return edition
