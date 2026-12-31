"""Replays of the provider failures that cost Hermes whole editions (#110, #82).

Each replay runs the real build, curation, render and google-genai SDK. Only the
network is faked, with the status codes and messages copied from the Actions
logs, so the request URLs asserted here are the ones production would send.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx2  # the HTTP client the pinned google-genai uses
import pytest
import requests

from src import build as build_mod
from src import config, curate, weather

ROOT = Path(__file__).resolve().parents[1]
PRIMARY = "gemini-2.5-flash"
FALLBACK = "gemini-3.5-flash-lite"
LINK = "https://example.org/world/recorded-story"

STORY = {
    "title": "Recorded world story",
    "description": "A public source abstract.",
    "source": "Fixture",
    "section_hint": "world",
    "pub_date": "2026-11-06T10:00:00Z",
    "image": None,
    "link": LINK,
    "canonical_url": LINK,
}
CARD = {
    "id": "w1",
    "headline": "Recorded world story",
    "summary": "A public source abstract.",
    "source": "Fixture",
    "link": LINK,
    "lead": True,
}

# Provider text exactly as logged.
VERSION_REFUSED = (
    400,
    "INVALID_ARGUMENT",
    "Developer instruction is not enabled for api version v1. "
    "Use api version v1beta instead.",
)
OVERLOADED = (503, "UNAVAILABLE", "This model is currently experiencing high demand.")
RETIRED = (
    404,
    "NOT_FOUND",
    "This model models/gemini-2.5-flash-lite is no longer available to new users.",
)


def _forecast() -> dict:
    return {
        "daily": {
            "time": [f"2026-12-{day}" for day in range(14, 21)],
            "weather_code": [0] * 7,
            "temperature_2m_max": [4.0] * 7,
            "temperature_2m_min": [-2.0] * 7,
            "precipitation_probability_max": [10] * 7,
            "wind_speed_10m_max": [12.0] * 7,
        }
    }


class _Reply:
    def __init__(self, status: int = 200):
        self.status_code = status

    def raise_for_status(self) -> None:
        if self.status_code != 200:
            raise requests.HTTPError(f"{self.status_code} Client Error: Too Many Requests")

    def json(self) -> dict:
        return _forecast()


@pytest.fixture
def daily(monkeypatch, tmp_path):
    """The real build in a scratch folder, with scripted provider answers."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "template").symlink_to(ROOT / "template")
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test-only")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(config, "CURATE_MODEL", PRIMARY)

    state = SimpleNamespace(
        gemini=[], weather=[], sleeps=[],
        gemini_rule=lambda version, model: None,
        weather_rule=lambda attempt: _Reply(),
        served=lambda model: model,
    )

    # `curate.time` and `weather.time` are the same module; patch the call once.
    monkeypatch.setattr(curate.time, "sleep", state.sleeps.append)

    def answer(request):
        version, _, call = request.url.path.lstrip("/").partition("/models/")
        model = call.removesuffix(":generateContent")
        assert "systemInstruction" in json.loads(request.content)
        state.gemini.append((version, model))
        failure = state.gemini_rule(version, model)
        if failure:
            code, status, message = failure
            return httpx2.Response(
                code, json={"error": {"code": code, "status": status, "message": message}}
            )
        edition = json.dumps({"sections": [{"id": "world", "stories": [CARD]}]})
        return httpx2.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [{"text": edition}]}}],
            "modelVersion": state.served(model),
        })

    real_client = curate.genai.Client

    def offline_client(*, http_options=None, **kwargs):
        options = http_options or curate.types.HttpOptions()
        options.httpx_client = httpx2.Client(transport=httpx2.MockTransport(answer))
        return real_client(http_options=options, **kwargs)

    monkeypatch.setattr(curate.genai, "Client", offline_client)

    def forecast(url, **kwargs):
        assert url == weather.OPEN_METEO_URL
        state.weather.append(url)
        return state.weather_rule(len(state.weather))

    monkeypatch.setattr(weather.requests, "get", forecast)

    registry = SimpleNamespace(for_tiers=lambda tiers: registry)
    monkeypatch.setattr(build_mod, "fetch_all", lambda: [{"_src": "fixture"}])
    monkeypatch.setattr(build_mod, "normalize", lambda raw: [dict(STORY)])
    monkeypatch.setattr(build_mod, "load_registry", lambda path: registry)
    monkeypatch.setattr(build_mod, "discover", lambda *a, **k: SimpleNamespace(fresh=[]))
    monkeypatch.setattr(build_mod, "select_following", lambda *a, **k: [])
    monkeypatch.setattr(build_mod, "following_seeds", lambda *a, **k: [])
    monkeypatch.setattr(
        build_mod, "build_sports_desk", lambda: SimpleNamespace(payload={}, metrics={})
    )
    monkeypatch.setattr(
        build_mod, "suppress_sports_editorial_duplicates", lambda stories, sports: (stories, 0)
    )
    monkeypatch.setattr(build_mod, "attach_sports_to_edition", lambda edition, sports: None)
    monkeypatch.setattr(build_mod, "resolve_images", lambda edition: None)

    def published() -> dict:
        page = (tmp_path / "docs" / "index.html").read_text(encoding="utf-8")
        edition = json.loads((tmp_path / "data" / "latest.json").read_text(encoding="utf-8"))
        world = next(s for s in edition["sections"] if s["id"] == "world")
        assert [s["headline"] for s in world["stories"]] == [CARD["headline"]]
        assert CARD["headline"] in page
        return edition

    ledgers: list[Path | None] = []
    write = build_mod.EditionEvidence.write  # conftest already points this at a scratch root

    def recording_write(self, html_path, **kwargs):
        ledgers.append(write(self, html_path, **kwargs))
        return ledgers[-1]

    monkeypatch.setattr(build_mod.EditionEvidence, "write", recording_write)

    def evidence() -> dict:
        (path,) = ledgers
        return json.loads(path.read_text(encoding="utf-8"))

    state.published, state.evidence = published, evidence
    return state


def _v1_refuses_instructions(version, model):
    return VERSION_REFUSED if version == "v1" else None


# --- Whole-build replays ---------------------------------------------------


def test_6_november_api_version_400_still_publishes(daily, caplog):
    daily.gemini_rule = _v1_refuses_instructions

    with caplog.at_level(logging.WARNING):
        assert build_mod.main() == 0

    assert daily.published()["weather"]["condition"]
    assert daily.gemini == [("v1", PRIMARY), ("v1beta", PRIMARY)]
    assert "retrying once on v1beta" in caplog.text


def test_18_december_503_then_shipped_fallback_still_publishes(daily, caplog):
    """Uses the default fallback: the retired model answers 404, as it did then."""

    def rule(version, model):
        if model == PRIMARY:
            return OVERLOADED
        return RETIRED if model == "gemini-2.5-flash-lite" else None

    daily.gemini_rule = rule

    with caplog.at_level(logging.WARNING):
        assert build_mod.main() == 0

    daily.published()
    assert daily.gemini == [("v1", PRIMARY)] * 4 + [("v1", FALLBACK)]
    assert f"DEGRADED edition: falling back to {FALLBACK}" in caplog.text
    assert daily.evidence()["model"]["fallback_used"] is True


@pytest.mark.parametrize("failure", ["rate_limited", "timeout"])
def test_14_december_weather_failure_publishes_without_the_block(daily, caplog, failure):
    def rule(attempt):
        if failure == "timeout":
            raise requests.ReadTimeout("Read timed out. (read timeout=20)")
        return _Reply(429)

    daily.weather_rule = rule

    with caplog.at_level(logging.WARNING):
        assert build_mod.main() == 0

    assert daily.published()["weather"] == {}
    assert len(daily.weather) == 2
    assert "publishing without the weather block" in caplog.text
    assert daily.evidence()["stages"]["weather"] == "unavailable"


# --- The edges of each change ----------------------------------------------


def test_ordinary_day_is_one_gemini_call_one_forecast_and_no_warning(daily, caplog):
    with caplog.at_level(logging.WARNING):
        assert build_mod.main() == 0

    assert daily.gemini == [("v1", PRIMARY)]
    assert len(daily.weather) == 1
    assert daily.sleeps == []
    assert daily.evidence()["stages"]["weather"] == "complete"
    quiet = {"the-daily.curate", "the-daily.weather"}
    assert [r.message for r in caplog.records if r.name in quiet] == []


def test_weather_recovers_on_the_single_retry(daily):
    daily.weather_rule = lambda attempt: _Reply(429 if attempt == 1 else 200)

    assert build_mod.main() == 0
    assert daily.published()["weather"]["high"] == 4
    assert len(daily.weather) == 2


def test_api_version_is_explicit_whatever_the_sdk_environment_says(daily, monkeypatch):
    monkeypatch.setenv("GOOGLE_GENAI_API_VERSION", "beta")

    assert build_mod.main() == 0
    assert daily.gemini == [("v1", PRIMARY)]


def test_version_switch_is_tried_once_then_the_build_fails(daily):
    daily.gemini_rule = lambda version, model: VERSION_REFUSED

    assert build_mod.main() == 1
    assert daily.gemini == [("v1", PRIMARY), ("v1beta", PRIMARY)]


def test_any_other_400_is_not_retried_on_another_version(daily):
    daily.gemini_rule = lambda version, model: (400, "INVALID_ARGUMENT", "API key not valid.")

    assert build_mod.main() == 1
    assert daily.gemini == [("v1", PRIMARY)]


def test_version_switch_keeps_the_full_503_budget_and_carries_to_the_fallback(daily):
    def rule(version, model):
        if version == "v1":
            return VERSION_REFUSED
        return OVERLOADED if model == PRIMARY else None

    daily.gemini_rule = rule

    assert build_mod.main() == 0
    assert daily.gemini == (
        [("v1", PRIMARY)] + [("v1beta", PRIMARY)] * 4 + [("v1beta", FALLBACK)]
    )


def test_configured_v1beta_switches_back_to_v1(daily, monkeypatch):
    monkeypatch.setattr(config, "CURATE_API_VERSION", "v1beta")
    daily.gemini_rule = lambda version, model: VERSION_REFUSED if version == "v1beta" else None

    assert build_mod.main() == 0
    assert daily.gemini == [("v1beta", PRIMARY), ("v1", PRIMARY)]


def test_a_substituted_model_is_named_in_the_log(daily, caplog):
    """December 2026: 2.5 Flash was requested and 3.5 Flash-Lite answered."""
    daily.served = lambda model: FALLBACK

    with caplog.at_level(logging.WARNING):
        assert build_mod.main() == 0

    assert (
        f"MODEL SUBSTITUTED: requested {PRIMARY} but the provider answered with {FALLBACK}"
        in caplog.text
    )
