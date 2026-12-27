# Hermes Sentinel — audit ledger

**Authority:** [issue #76](https://github.com/BenWassa/Hermes/issues/76). **Writing branch:** [sentinel/reviews](https://github.com/BenWassa/Hermes/tree/sentinel/reviews). **Production:** main (read-only to Sentinel). **Timezone:** America/Toronto.

Sentinel is the Git-backed, independently reviewed evidence and decisions ledger for the scheduled ChatGPT weekly Hermes editorial review, with historical or optional daily audits. It is not production code, a live newspaper archive, or a substitute for primary source reporting. Auditor findings are judgments; they do not authorize implementation.

## Paths and independent owners

| Path | Owner | Purpose |
| --- | --- | --- |
| docs/sentinel/daily/YYYY-MM-DD.md | Optional daily reviewer only | Historical/optional one report per **Toronto edition date**, never per UTC run |
| docs/sentinel/weekly/YYYY-Www.md | Weekly schedule only | One report per Toronto ISO Monday–Sunday week |
| docs/sentinel/FINDINGS.md | Weekly schedule only | Stable HQA IDs, observations, status and action history |
| docs/sentinel/templates/DAILY.md; templates/WEEKLY.md | Infrastructure (#76) | Report formats, not audits |
| docs/sentinel/examples/* | Infrastructure (#76) | **Smoke tests only**; exclude from statistics |
| docs/sentinel/HISTORY_INDEX.md and retrospective research | [Historical audit #75](https://github.com/BenWassa/Hermes/issues/75) | Reserved for the history owner; #76 does not populate it |

Daily review is optional; the daily schedule is not required or a coverage target. Daily reviewers must not edit FINDINGS or weekly. Weekly must not rewrite daily evidence. Neither schedule owns history, templates, README or examples; changes to this contract require explicit owner direction. #75 must coordinate any additions to this branch and avoid overwriting prospective files; its independent research branch remains isolated until deliberate integration.

## Edition review rubric (weekly samples or optional daily audits)

Review the *actual edition for the America/Toronto date*, its available embedded JSON, and the corresponding full-SHA Git commit. The mutable homepage cannot prove historical publication. Record the publication time (Toronto time and original timezone), observed check time, edition SHA, cutoff assumptions, and build/deployment evidence when inspectable. If absent, distinguish an actual verified non-publication from a transient fetch failure. Never use yesterday's edition as today's.

Grade these dimensions **Pass / Concern / Not evaluated**, with brief anchored evidence: factual accuracy and source fidelity; significant omissions; editorial ranking and classification; analytical depth; source diversity; Toronto/Canada relevance; duplication/staleness; UX/presentation; publication reliability only where it materially affects reading. Prioritize accuracy, relevance, useful context, and credible diverse sources over punctuality or completeness for its own sake. Consider opinion/reporting separation, Voices/Following and Sports when applicable to reader value. Pass requires an actual check; unreviewed sections are not passes. Disclose the assessed denominator and any inaccessible content.

Every material observation includes:
1. Original short claim or missing event, visible location and **commit-pinned edition URL** with complete SHA; an operational claim needs timestamped workflow/deployment evidence instead.
2. Independent reputable or primary **source URL**, publisher, publication/event timestamp, and checked-at time. Explain whether it was knowable *by the edition publication cutoff*. Do not treat hindsight or a later correction as an original defect.
3. Dimension, severity (**Critical, Major, Minor, Opportunity**), confidence (**High, Medium, Low**), evidence state, reader impact, contradictory evidence/limitations and current matching GitHub issue/PR if found.
4. Root-cause claim only when supported by runtime or code evidence. Otherwise mark **cause hypothesis**. Never infer the candidate pool, provider behavior, or editorial model reasoning from the output.

**Evidence state:** Verified defect = direct edition claim plus decisive contemporaneous check; Supported concern = credible incomplete check; Hypothesis = unverified causal or counterfactual claim; Editorial preference = reasoned subjective call; Not assessable = inadequate evidence. Separate these in counts. **Severity:** Critical = dangerously/materially incorrect high-impact information or sustained failure that prevents reading; Major = serious omission, accuracy, ranking or material availability defect; Minor = localized problem; Opportunity = unproven improvement. Severity is distinct from confidence.

A significant omission requires a contemporaneous event with verifiable significance and the reason it deserved inclusion relative to the published edition; without the original candidate pool, do not claim the model rejected it. An isolated incident is not a recurrent pattern; a repeated output symptom is not a confirmed root cause. Respect paywalls; store no licensed full article bodies, secrets or private internal model reasoning.

## Identity and finding register

Optional daily reports use report-local **D-01, D-02...** for individual observations. Weekly direct samples use report-local **W-01, W-02...**, linked to the ISO weekly report, exact edition date and commit-pinned evidence. These are not retroactive daily observations. Daily can attach an existing HQA ID only after reading FINDINGS; it cannot allocate one. Weekly owns persistent **HQA-001, HQA-002...** IDs for one stable, falsifiable issue across dates. Allocate next integer after the maximum existing entry **after a fresh fetch**. Match new incidents to existing trigger/impact/mechanism before allocating. Link original dated D-IDs or weekly report-local W-IDs with edition dates in the register. Preserve historical identifiers and distinguish the two evidence types. Retain IDs permanently; merge duplicates by marking one Superseded by HQA-### rather than renumbering or deleting. One report re-reviewed twice still counts as one edition.

**Finding lifecycle:** Open → Monitoring → Resolved / Rejected / Superseded, with dated transitions. **Action lifecycle** is independent: Not proposed → Proposed → Owner approved / Deferred / Declined → Implemented → Verified / Reopened. An implementation is not verified until measured on later editions.

## Weekly assessment and owner decisions

**Owner-directed revision: 2026-12-27.** Applies prospectively; historical reports, findings, D-IDs, and decisions remain intact.

**Purpose:** Hermes is a personal newspaper for one reader. Judge whether it is worth reading, not whether it meets a commercial service-level target. Prioritize factual accuracy, source credibility, editorial relevance, meaningful selection and analytical depth, with constructive attention to psychology, business/markets, world affairs and consequential Toronto/Canadian news. Avoid padding with celebrity, sports or routine crime merely to fill space; distinguish preferences from factual defects. Consider readability and diversity where they improve the reading experience.

**Weekly sampling:** At the Sunday review cutoff, identify actual distinct editions published within the ISO Monday–Sunday Toronto week (use commit-pinned output and embedded data when available). Directly inspect two or three editions, preferably spread across early/middle/late available dates; if fewer exist, inspect those available. Record selection rule, exact dates, commit URLs, observed-at time, number sampled / known available, and number of claims/cards or sections actually checked where applicable. Record inaccessible editions and any incomplete Sunday cutoff; do not count unsampled content as pass or infer a week-wide rate from a small sample. Independently check material claims and significant omissions against sources knowable at the edition cutoff. Existing genuine daily reports are optional supporting evidence, never a prerequisite, and must not double-count a sampled edition. Missing daily reports are not a defect, KPI, or recommendation to restore auditing. Do not fabricate daily reports.

**Operational checks:** Availability is secondary; investigate sustained or materially reader-disruptive nonpublication, stale content or repeated access failures. Punctuality is low priority; ordinary late editions or a missed 06:30 target do not justify a recommendation by themselves. Retain historical operational findings and evidence without treating old service targets as current priorities. Check relevant main code, issues/PRs and #75 baseline when needed to test a material finding; compare like denominators, avoid invented trends, and favor low-cost bounded improvements. Present **at most three** improvement proposals, each with impact, frequency, uncertainty, likely cause vs proven cause, existing issue/PR matching, alternative approaches, bounded acceptance tests, risks, owner decision (default Pending), and post-merge verification plan. Do not create/close issues, open PRs, merge or edit production automatically.

After **2–4 weekly reviews with actual edition samples** under this revised rubric, calibrate the auditor against at least five independently adjudicated examples covering true defects, true negatives, uncertain omissions, cutoff issues and subjective choices. Record disagreements, false positives, missed errors where discoverable, paywall/access limitations and changes to judgment criteria. Do not report recall without a known denominator.

## Conflict-safe GitHub connector protocol — mandatory on each scheduled run

1. Read main **only without writing**, for immutable edition evidence, relevant code and historical baseline. Read target branch sentinel/reviews and the exact report path. Determine file key in America/Toronto. **Never omit the branch argument on writes**, and never force-push, merge or edit main.
2. First run: create just the correctly keyed report if absent. Rerun: reread the existing file, reuse its report-local IDs, merge genuinely new evidence/revisions and explain changed conclusions in its revision log. No-op if substantively unchanged. Never make duplicates such as suffix -2.
3. Updates must use the blob SHA from the **latest fetch** in GitHub Contents API; that SHA is a compare-and-swap precondition. For 409/422 conflicts, refetch and reconcile semantically before retrying **at most twice**. Never overwrite a newer assessment blindly. Do not run two writes to the same file in parallel.
4. For weekly: refetch FINDINGS, match existing HQA IDs and allocate any new ID, write register using its blob SHA, then write/update that week's report **sequentially**. On a conflict repeat HQA allocation against the new register. If only one succeeds, report partial persistence and reconcile on next run.
5. **PERSISTED** requires GitHub to return a commit SHA **and** a subsequent fresh read of the branch/path confirming date/report key and expected content. Return verified commit and file URL. Existing unchanged content may be PERSISTED after fresh read, linked to the file and latest commit if known; do not invent a new write.
6. Permission/approval, tool, evidence or conflict failure: deliver full audit text labelled **NOT PERSISTED**, the attempted path, reason and recovery step. Never silently fall back to default main. A returned success without readback is **NOT VERIFIED** and must not be represented as persisted.

GitHub Contents commits are per-file, not transactional across files; partial weekly commits must be flagged. Auditor cannot infer branch write authorization for future schedule contexts merely from this setup's account permissions. Neither branch nor data structure is a GitHub Actions scheduled runner.

## Frozen historical research handoff

The #75 research-only retrospective is merged on main as
[`research/historical-audit/HISTORY_INDEX.md`](https://github.com/BenWassa/Hermes/blob/main/research/historical-audit/HISTORY_INDEX.md)
and [`BASELINE_2026-10-22.md`](https://github.com/BenWassa/Hermes/blob/main/research/historical-audit/BASELINE_2026-10-22.md).
Weekly reviewers may **read those files on main** as a dated calibration baseline,
but must distinguish the retrospective research's `HA-##` labels from persistent
weekly-owned `HQA-###` findings. Do not import stale research as new daily
observations or assume unavailable model candidate pools. The reserved
`docs/sentinel/HISTORY_INDEX.md` remains intentionally absent; do not
duplicate the historical rows merely to make a second index.

## Initial validation

The examples folder contains a **manual connector write/readback smoke test**, not daily or weekly schedule execution or evidence of editorial quality. Historical daily and weekly runs remain evidence of their own execution only. The weekly (Sunday afternoon Toronto) review is the active oversight cadence; daily auditing is optional and not required. Each weekly run must independently persist and verify its report, or return explicit NOT PERSISTED / PARTIAL PERSISTENCE / NOT VERIFIED. Do not represent an unexecuted schedule as tested.
