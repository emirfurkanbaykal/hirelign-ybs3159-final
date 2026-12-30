# Golden set

Ground truth for the matching and scoring engine (S2-4, S2-5, S2-6). Every case pairs a
structured CV with a job posting and states what a careful human reviewer expects:

| Field | Meaning |
|---|---|
| `expected_score_range` | `[min, max]`, inclusive. A range, not a number, because LLM scoring is not deterministic. |
| `expected_missing_critical_skills` | Required skills the CV lacks (names as in `job.annotations.required_skills`). |
| `expected_status` | `LOCKED` (0-64), `WARNING_ACTIVE` (65-79) or `APPROVED` (80-100). |

The file is `golden_set.json` (static JSON, 15 cases). **Everything in it is synthetic**: no
real resume, person, company or contact detail.

## What a case contains

```jsonc
{
  "id": "partial-backend-missing-kubernetes-en",   // stable, kebab-case
  "scenario": "partial_missing_critical",          // what the case tests (see below)
  "cv_language": "en", "job_language": "en",
  "rationale": "...",                              // why the expected values are what they are
  "cv": { ... },                                   // the production CV schema (app/schemas/cv.py)
  "job": {
    "title": "...", "company": "...",
    "description": ["line", "line", "..."],        // the text as a user would paste it (a list of lines is joined with \n)
    "annotations": {                               // human labels: never given to the engine
      "required_skills": ["Python", {"name": "Kubernetes", "aliases": ["k8s"]}],
      "preferred_skills": ["AWS"],
      "min_years_experience": 3
    }
  },
  "expected_score_range": [68, 78],
  "expected_missing_critical_skills": ["Kubernetes"],
  "expected_status": "WARNING_ACTIVE"
}
```

The CV uses the production schema, so it stays valid as the schema evolves. The job posting is
what the user enters (title, optional company, free text); the future job parser (S2-2) turns it
into a structure. The **annotations** are labels, not the parser's schema: they say which skills
are critical, so that the data can be checked and the engine's "missing skills" can be compared.

## Scenarios

`perfect_match` (> 90) · `strong_match` · `complete_mismatch` (< 40) · `partial_missing_critical`
(65-79, one gap) · `title_differs_skills_match` · `cross_language_synonyms` (Turkish CV, English
posting) · `boundary_below_warning` · `boundary_above_approved` · `experience_gap` ·
`adjacent_field`. Four are mandatory (perfect, mismatch, partial, titles differ), the rest cover
the traffic-light thresholds, language and seniority. The file also covers both Turkish and
English, CV and posting in different languages, and at least 10 different job titles.

## How the expected values were chosen

Labels follow this rubric (the scoring formula of S2-5 is tuned *to* the labels, not the other
way round):

| Situation | Expected |
|---|---|
| All required skills, experience met or exceeded, all preferred skills | above 90 |
| All required skills, some preferred missing or a small shortfall | 80-92 |
| Everything except exactly one required skill | 65-79 |
| Two or more required skills missing | below 50 |
| All required skills, but far too little experience | 50-64 |
| A different field, no required skill present | below 40 |

These are initial judgments by the authors of the data. **The product owner should review them**,
especially the borderline cases (`experience_gap`, `adjacent_field`, the two `boundary_*` cases).
Change a label together with its `rationale`.

## Checking the file

```bash
python -m tests.golden_set          # validates the file and prints a summary
pytest tests/test_golden_set_data.py tests/test_golden_set_evaluation.py
```

The checks go beyond the schema. They fail if, for example:

* a skill labelled "missing" is mentioned in the CV, or a required skill is absent from the CV but
  not listed as missing; a labelled skill never occurs in the posting;
* a case does not live up to its scenario (a "perfect match" below 91, a "partial match" with two
  gaps, a "title differs" case whose titles are the same, an "experience gap" with enough years);
* an expected range is wider than 15 points or crosses a traffic-light threshold;
* required scenarios, statuses, languages or enough distinct job titles are missing;
* anything looks real (see below).

## Privacy: how "nothing real" is enforced

* Person names use a reserved placeholder surname (`Doe`, `Roe`, `Örnek`, `Deneme`, `Kurgu`,
  `Hayal`, `Numune`, `Taslak`, ...); companies and schools start with a reserved prefix (`Acme`,
  `Globex`, `Initech`, `Örnek`, `Deneme`, `Kurgu`, ...).
* E-mail addresses use `example.com`, `example.org` or `example.net` (reserved by RFC 2606).
* Phone numbers, profile links and web addresses are not used at all; text that looks like a
  phone number, a national ID number or an IBAN fails the check (it reuses the redaction patterns
  of the application's logging).
* The lists of allowed surnames and prefixes are in `tests/golden_set/checks.py`.

## Adding a case

1. Copy an existing case in `golden_set.json` and change it; keep the naming rules above.
2. Write dates as `YYYY-MM` (or `Present`; it means 2026-10 for the experience checks).
3. Run `python -m tests.golden_set`. Fix every problem it lists.

## Evaluating the engine (S2-4, S2-5)

The engine is anything with `async match(cv, job) -> ObservedMatch` (`tests/golden_set/evaluation.py`).
It receives the CV and the posting **as the user entered it** (`JobInput`): never the labels or
the expected values. `ObservedMatch` holds the score, the status and the missing critical skills.

```bash
python -m tests.golden_set --matcher package.module:factory        # all cases
python -m tests.golden_set --matcher package.module:factory --case perfect-backend-python-en
```

`factory` is a function without arguments that returns the engine (or the engine object itself).
The exit code is 0 when every case passes. The report shows the pass rate, score-in-range rate,
status accuracy, precision and recall of the missing skills, results per scenario and each
problem. A case passes when the score is in its range, the status is right, and exactly the
expected skills are reported missing (names or aliases, case ignored). An engine that raises an
error fails that case only; the error message is never printed (it could contain CV text).

To run it as a regression test after a prompt or formula change, wire the engine into the
`golden_matcher` fixture of `tests/live/test_golden_set_live.py` and run
`pytest tests/live/test_golden_set_live.py --live`. Until the engine exists that test is skipped.

## Calibration with the scoring formula (S2-5)

The scoring formula (`app/services/scoring/formula.py`) was evaluated against these labels. Eleven
of the fifteen ranges held as first written. Four did not, and none could have been met by any
sensible formula, so they were changed (the status bands, LOCKED / WARNING_ACTIVE / APPROVED,
did not change):

| Case | Was | Now | Why |
|---|---|---|---|
| `title-differs-analyst-vs-bi-specialist-tr` | 82-92 | 80-92 | All required skills met, one preferred missing: the rubric says 80-92; the 82 was arbitrary. |
| `boundary-above-approved-devops-en-tr` | 80-86 | 80-88 | It has *more* preferred skills than the case above and was labelled lower: contradictory. |
| `boundary-below-warning-frontend-en` | 58-64 | 28-40 | Two critical gaps of six. One gap already costs 10-26 points, so two cannot score higher than the 65-79 cases. |
| `adjacent-field-qa-vs-backend-en-tr` | 45-60 | 22-34 | Same reason: two of five required skills missing. |

These four ranges are now a regression baseline for the formula rather than an independent
judgment: review them, and change the formula and the ranges together.

Evaluate the whole pipeline (offline: perfect parsing and a toy embedding model, no network; live:
the real language and embedding models) with:

```bash
python -m tests.golden_set --matcher tests.golden_set.scoring_adapter:offline_matcher
python -m tests.golden_set --matcher tests.golden_set.scoring_adapter:live_matcher
```
