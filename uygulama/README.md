# Hirelign (CookiEZ.ai) Backend

FastAPI backend for the Hirelign career decision-support platform: CV parsing and review, an honest
match score with a traffic light, CV tailoring without invented facts, a cover letter, an ATS PDF,
job search, a saved CV and job alerts, accounts with e-mail or Google, KVKK/GDPR consent, data copy
and erasure.

**Start here:**

| You want to | Read |
|---|---|
| Build a new frontend (React/Vite, GPT) | [`docs/frontend/README.md`](docs/frontend/README.md): API contract, rules, demo server, checklist |
| Run a demo without an OpenAI key (presentation, frontend work) | `python -m scripts.demo_server` → http://localhost:8000, user `demo` / `Hirelign-Sunum-2026` |
| Know what is legally done and what is left before real users | [`docs/hukuki-uyum.md`](docs/hukuki-uyum.md) |
| Regenerate the API contract after a backend change | `python -m scripts.export_api_contract` (a test fails if you forget) |

## Requirements

- Python 3.10 or newer

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env               # Windows: copy .env.example .env
```

Edit `.env` if needed. The application refuses to start if a required variable is
missing or invalid, and the error message names the variable.

| Variable               | Required | Description                                                          |
|------------------------|----------|----------------------------------------------------------------------|
| `ENVIRONMENT`          | yes      | `development`, `test` or `production`                                |
| `CORS_ALLOWED_ORIGINS` | yes      | Comma-separated frontend origins. No wildcard. Streamlit: port 8501. The web app (`web/`) is on the API's own origin and needs none |
| `APP_NAME`             | no       | Defaults to `CookiEZ.ai`                                             |
| `DEBUG`                | no       | Defaults to `false`. Must be `false` when `ENVIRONMENT=production`   |
| `WEB_ENABLED`          | no       | Defaults to `true`: serve the promotional site (`site/`) at `/` and the web app (`web/`) at `/panel/`. `false` serves the API alone |
| `LOG_LEVEL`            | no       | `DEBUG`, `INFO` (default), `WARNING`, `ERROR`, `CRITICAL`            |
| `MAX_PDF_SIZE_MB`      | no       | Largest accepted PDF, default `10`                                   |
| `MAX_PDF_PAGES`        | no       | Largest accepted page count, default `10`                            |
| `MIN_CHARS_PER_PAGE`   | no       | Average readable characters per page below which a PDF counts as scanned, default `100` |
| `CV_PARSE_MAX_RETRIES` | no       | Repeats when the model's answer is unusable, default `2` (max `5`)   |
| `MIN_CV_TEXT_CHARS`    | no       | Fewer non-whitespace characters than this are "too short to be a CV", default `100` |
| `MAX_CV_TEXT_CHARS`    | no       | Longer text is rejected (never cut off silently), default `30000`    |
| `MAX_CORRECTION_OPERATIONS` | no  | Largest accepted batch of corrections, default `100`                 |
| `OPENAI_API_KEY`       | for LLM  | Your own key. Only in your local `.env`. The app starts without it   |
| `LLM_MODEL`            | no       | Defaults to `gpt-4o-mini`; change it here if the model is retired    |
| `LLM_TEMPERATURE`      | no       | Defaults to `0.0`. Set empty to omit it (some models reject it)      |
| `CV_WRITER_MODEL`      | no       | Writes the tailored CV and the cover letter, default `gpt-6.1-terra` |
| `CV_WRITER_REASONING_EFFORT` | no | How much that model thinks first (billed as output), default `low`; empty omits it |
| `LLM_TIMEOUT_SECONDS`  | no       | Per-call timeout in seconds, default `90` (a CV parse can take 30 s)  |
| `LLM_MAX_RETRIES`      | no       | Retries after the first attempt, default `3`                         |
| `LLM_RETRY_BASE_DELAY_SECONDS` | no | First backoff delay (doubles each retry), default `1.0`            |
| `LLM_MAX_OUTPUT_TOKENS`| no       | Upper bound of generated tokens per call, default `12000` (a structured CV answer is long) |
| `LLM_ZDR_CONFIRMED`    | prod     | Must be `true` when `ENVIRONMENT=production` (see below)             |
| `LLM_PROVIDER`         | no       | Only `openai` for now                                                |
| `MATCH_JUDGE_ENABLED`  | no       | Verified second look at requirements the embeddings left open, default `true` (see "Match quality") |
| `PARTIAL_CREDIT_FLOOR` / `PARTIAL_CREDIT_MAX` | no | Part credit for a similar skill under the threshold: from `0.65`, at most `0.5` of a requirement |

The web page has its own settings (`BACKEND_URL`, `FRONTEND_MAX_UPLOAD_MB`, `BACKEND_TIMEOUT_SECONDS`): see "Web interface" below.

Real environment variables take precedence over values in `.env`.
`.env` is git-ignored; only `.env.example` is tracked. Never put real secrets in `.env.example`.

## LLM access

Business code depends only on the interface `ILLMProvider` (`app/core/llm/`) and the
domain errors next to it. The concrete adapter `OpenAIProvider`
(`app/services/llm/openai_provider.py`) is the **only** module that imports the
`openai` SDK; a test enforces this. Get the configured provider from the factory:

```python
from app.core.config import get_settings
from app.core.llm import ILLMProvider, LLMParsingError, LLMUnavailableError
from app.services.llm import build_llm_provider

provider: ILLMProvider = build_llm_provider(get_settings())
text = await provider.generate_text(system="...", user="...")
parsed = await provider.generate_structured(system="...", user="...", schema=MyModel)
# parsed.content is a validated MyModel; also .model, .attempts, .latency_ms, token counts
```

Behaviour:

- **Structured output:** uses OpenAI Structured Outputs with a Pydantic model (strict JSON
  schema). In the Responses API this is the `text_format` parameter, the counterpart of
  `response_format` in Chat Completions.
- **Retries:** timeouts, connection errors, rate limits (429) and server errors (5xx) are
  retried with exponential backoff (`tenacity`), up to `LLM_MAX_RETRIES`. After the last
  attempt `LLMUnavailableError` is raised (`LLMTimeoutError` / `LLMRateLimitError` when that
  was the cause; both are subclasses of `LLMUnavailableError`).
- **No retry:** authentication, unknown model, quota problems and rejected requests raise
  `LLMConfigurationError`.
- **Unusable answers:** refusal, empty/truncated output or output that does not match the
  schema raises `LLMParsingError` (`issues` = field paths only). The provider does not retry
  this; the calling service decides.
- **Domain errors only:** no OpenAI exception ever leaves the adapter, so one failed call
  never breaks the provider or the application.
- **Privacy:** requests are sent with `store=False`. Logs contain metadata only (model,
  attempts, latency, token counts), never prompts or answers.

**Data protection.** Zero data retention is an account/contract setting that code
cannot verify. Until the project moves to an OpenAI plan with those terms:
use synthetic data only (or your own CV on your own machine), keep personal files
in `local_data/` (git-ignored), and keep `LLM_ZDR_CONFIRMED` unset. In development the
app logs a warning at startup; with `ENVIRONMENT=production` it refuses to start
unless `LLM_ZDR_CONFIRMED=true`.

### Checking the real connection (optional, uses your key)

```bash
python -m scripts.llm_smoke        # two tiny prompts, prints metadata only
pytest --live                      # also runs the live test in tests/live
```

Without `--live`, `pytest` never calls the network. Retry and error behaviour is tested
against a fake HTTP transport (the real SDK runs, only the network is faked), and
`tests/fakes.py` provides `FakeLLMProvider` for service tests (script the answers, no key).

## Error handling

All errors the application raises on purpose derive from `BaseAppException`
(`app/core/exceptions.py`) and carry a stable `code` and an `http_status`
(`ParsingError`, `ValidationAppError`, and the LLM errors in `app/core/llm/errors.py`).
Third-party exceptions are wrapped into these types at the boundary.

Global handlers (`app/core/errors.py`) make every error path answer with the same body:

```json
{"error": "Could not parse the CV", "code": "parsing_error", "request_id": "3f2a..."}
```

| Situation                         | Status | `code`                     | Notes                                          |
|-----------------------------------|--------|----------------------------|------------------------------------------------|
| Domain error (`BaseAppException`) | its own| its own                    | message is written to be safe to show          |
| Invalid request data              | 422    | `request_validation_error` | adds `details` (field + reason); never echoes submitted values |
| Framework HTTP error (404, 405…)  | as is  | `http_<status>`            | fixed message, `Allow` header kept             |
| Anything unexpected               | 500    | `internal_server_error`    | generic message; no traceback, no exception text |

Every response carries an `X-Request-ID` header (a valid client-supplied id is kept, anything
else is replaced by a generated one) and the same id appears in the log lines.

Raise domain errors from services; never raise `HTTPException` or return error dicts by hand:

```python
from app.core.exceptions import ParsingError

raise ParsingError("Could not parse the CV")   # never put CV content in the message
```

## Logging (PII-free)

`configure_logging()` runs at application start. Output format:
`timestamp level logger-name [request-id] message`.

Rules, enforced in code and tests:

1. **Log operations, never content.** Messages are string literals describing a status or
   an error type (`"domain_error type=%s code=%s status=%d"`). A static test fails the build
   if a log call uses an f-string, `exc_info` or `logger.exception`.
2. **Redaction filter.** Every record is scrubbed of e-mail addresses, phone numbers,
   Turkish national ID numbers and IBANs, and very long messages are cut off.
3. **No tracebacks.** Exception messages often contain the data that caused the error, so a
   logged exception is reduced to its type and the code location (`path:line in function`).
   This also covers the traceback uvicorn logs after a 500.
4. **Libraries kept quiet.** `openai`, `httpx` and `httpcore` stay at WARNING even when
   `LOG_LEVEL=DEBUG`.

The redaction filter is a safety net, not a licence to log content: patterns cannot recognise
arbitrary CV text or parsed JSON, so rule 1 is the real protection.

## PDF reading

Business code depends on the interface `PdfTextExtractor` (`app/core/pdf/`); the only module
that imports `pdfplumber` is `app/services/pdf/pdfplumber_extractor.py` (a test enforces this), plus `inspector.py`, which
reads the PDFs the application *makes* (fonts, text, structure) for the PDF checks.

```python
from app.core.config import get_settings
from app.core.pdf import PdfError, PdfTextExtractor
from app.services.pdf import build_pdf_extractor

extractor: PdfTextExtractor = build_pdf_extractor(get_settings())
document = await extractor.extract(pdf_bytes)   # raises a PdfError subclass on problems
document.pages, document.full_text, document.page_count
document.has_text_layer, document.links, document.warnings
```

Everything happens in memory (`io.BytesIO`); pdfplumber runs in a worker thread
(`run_in_threadpool`), so the event loop is never blocked.

| Problem                                   | Error                     | `code`                 | HTTP |
|-------------------------------------------|---------------------------|------------------------|------|
| Not a PDF (checked by `%PDF-` signature)  | `PdfUnsupportedTypeError` | `pdf_unsupported_type` | 415  |
| Larger than `MAX_PDF_SIZE_MB`             | `PdfTooLargeError`        | `pdf_too_large`        | 413  |
| More than `MAX_PDF_PAGES` pages           | `PdfTooManyPagesError`    | `pdf_too_many_pages`   | 413  |
| Encrypted / password-protected            | `PdfEncryptedError`       | `pdf_encrypted`        | 422  |
| Damaged or malformed                      | `PdfCorruptError`         | `pdf_corrupt`          | 422  |
| No selectable text (scanned, image-only)  | `PdfScannedError`         | `pdf_scanned`          | 422  |

All of them extend `ParsingError`, so the global handlers already answer them with the
standard JSON error body. Size and page limits are checked before any text is extracted.

**Reading order.** Words are grouped into rows; a *gutter* is a vertical strip that almost no
row crosses, with substantial text on both sides. Full-width rows (a name header) are read in
place; blocks of other rows are read column by column, left to right. If a gutter looks
plausible but not clear enough, the page is read as one column and a warning is added to
`warnings`. A page with no gutter candidate is simply a single-column page.

**Normalization.** Unicode NFC; ligatures (`ﬁ`) become letters; unusual spaces, zero-width
characters and control characters are cleaned; icon-font glyphs inside a line become a
space; bullet glyphs (`•▪●◦…`, icon-font bullets, and leading `–`/`-`) become one `•` marker.
Wording, numbers and Turkish letters are never changed.

**Links.** URLs of link annotations go to `links` (`http`, `https`, `mailto`, `tel` only;
duplicates removed). Other schemes such as `javascript:` are dropped and counted in a warning.

**Scanned detection.** The average number of readable characters per page (whitespace and
`(cid:N)` markers excluded) is compared with `MIN_CHARS_PER_PAGE`. Pages without text in an
otherwise readable document get a warning, they are not silently skipped.

**Privacy.** Nothing is written to disk. The module logs counts and durations only
(`pdf_extracted pages=… chars=…`); the PDF libraries' own loggers are silenced because they
can log fragments of the document.

**Tests.** Synthetic PDFs are generated in memory with `reportlab` (dev dependency) and its
bundled Vera font, so no real CV is ever stored in the repository.

**Known limits.**
- No OCR: scanned documents are rejected with `pdf_scanned` (OCR is a separate future card).
- Any encrypted PDF is refused, including ones that would open without a password.
- Hidden text (white text, text outside the page) is extracted like any other text.
- Column detection is a geometric heuristic tuned on typical CV layouts; unusual layouts
  (text boxes, rotated text, tables spanning the page) can still be read in a less natural
  order. Such pages are flagged only when the heuristic notices the doubt.
- Processing time of a single file is bounded only by the size and page limits.

## CV schema

`app/schemas/cv.py` defines the structure a CV is parsed into. It is the target of the LLM's
structured output (S1-3) and the input of matching and rendering later.

```python
from app.schemas.cv import CV

cv = CV.model_validate(payload)          # dict -> typed, validated object (ValidationError if invalid)
cv = CV.model_validate_json(text)        # JSON text -> CV
schema = CV.model_json_schema()          # clean JSON Schema for OpenAI Structured Outputs
result = await provider.generate_structured(system=..., user=..., schema=CV)   # result.content is a CV
```

| Model            | Fields                                                                                          |
|------------------|-------------------------------------------------------------------------------------------------|
| `CV`             | `contact`, `summary`, `education[]`, `work_experience[]`, `skills`, `projects[]`, `certifications[]`, `languages[]`, `leadership_and_volunteering[]`, `references[]` |
| `ContactInfo`    | `full_name`, `email`, `phone`, `location`, `linkedin_url`, `github_url`, `website_url` (all optional) |
| `Education`      | `institution`, `degree`, `field_of_study`, `location`, `start_date`, `end_date`, `gpa`, `highlights[]` |
| `WorkExperience` | `company`, `job_title`, `location`, `subtitle`, `start_date`, `end_date`, `bullet_points[]`     |
| `SkillSet`       | `technical_skills[]`, `soft_skills[]`, `categories[]` (`SkillCategory`: `name`, `skills[]`), `user_attested[]` (S7-6: the skills the person added and confirmed; a subset of `technical_skills`; never set by the model) |
| `Project`        | `name`, `description`, `technologies[]`, `url`, `role`, `organization_or_supervisor`, `start_date`, `end_date`, `bullet_points[]` |
| `Certification`  | `name`, `issuer`, `date`                                                                        |
| `Language`       | `name`, `proficiency`                                                                           |
| `LeadershipRole` | `organization`, `role`, `start_date`, `end_date`, `bullet_points[]` (student clubs, societies, committees, volunteering) |
| `Reference`      | `name`, `title`, `organization`, `email`, `phone`                                               |

Schema v2 (card S7-1) added the last two models, the `subtitle`, `role`, `organization_or_supervisor`
and project date fields, and the skill groups. **Every new field is optional**, so a CV in the old shape
still validates and the API contracts only grew.

**Rules**

- **Everything descriptive is optional.** Unknown means `null`, so the model is never forced to
  invent a value. Lists default to `[]` (never `None`); a missing section is not an error.
- **Items must identify themselves:** `Project`, `Certification`, `Language` and `Reference` need a
  `name`; an `Education` entry needs an institution, degree or field of study; a `WorkExperience`
  entry needs a company or a job title; a `LeadershipRole` needs an organization or a role.
- **The summary keeps its bullets.** `summary` stays one text. If the CV's summary is a list of bullets
  it holds one line per bullet (newline-separated, no bullet symbols); a paragraph stays a paragraph.
  Readers that need the bullets split it with `splitlines()`.
- **Skill groups are a view of the skill list.** `technical_skills` is the truth: scoring reads it, and a
  group in `skills.categories` only holds skills that are in it (compared ignoring case). Taking a skill
  out of the list therefore takes it out of its group, and a group left empty disappears. When the model
  answers, a skill that it wrote only under a heading is added to `technical_skills` first
  (`CVExtraction`), so no skill is lost.
- **References are a third party's data.** They hold a name and contact details exactly as the CV prints
  them (never built or guessed). They are never logged (the parser logs only how many there are) and, from
  S7-2 on, never sent to the optimization model.
- **Lenient inputs, strict types.** Blank text becomes `None`, `null` lists become `[]`, blank list
  items are dropped. A wrong type (a number for text, a string for a list) is a
  `ValidationError`, as are unknown fields.
- **Dates are strings.** Month names and notations are converted when the meaning is certain
  (English and Turkish), everything else is kept exactly as written and never rejected:

  | Input                                              | Result       |
  |----------------------------------------------------|--------------|
  | `2020`                                             | `2020`       |
  | `2020-1`, `01/2020`, `Jan 2020`, `Ocak 2020`       | `2020-01`    |
  | `Present`, `current`, `Devam ediyor`, `Halen`      | `Present`    |
  | `Spring 2020`, `2019 - 2021`, `2020-01-15`, `13/2020` | unchanged |

- **Data minimization.** No date of birth, age, gender, nationality, marital status, photo or
  identity numbers; the schema has no field for them and rejects unknown fields.
- **The descriptions are prompts.** Every `description` (fields and classes) is sent to the model
  as an instruction. Changing a description changes the model's behaviour: re-run the live
  evaluation (S1-3) after editing one.

**OpenAI Structured Outputs.** Strict mode requires: an object at the root, `additionalProperties:
false` on every object, every property listed in `required` (optional values are `anyOf` with
`null`), at most 100 object properties and 5 levels of nesting, no recursion, and only a small
subset of JSON Schema keywords. The schema is flat (CV -> section -> item, 3 levels for the skill
groups; 61 properties for `CV`, 63 for `CVExtraction`, which tests keep under 70) and uses nothing
but those constructs. A test captures the schema that the real
OpenAI SDK sends for `CV` and checks all of these rules, so a change that breaks compatibility
fails the build. Pydantic's auto-generated field titles are left out (`CVModel` overrides
`model_json_schema`) because they only cost tokens. `pydantic` is pinned in `requirements.txt`
because the generated schema can differ between versions.

## CV parsing

`CVParser` (`app/core/cv/`) turns the raw text of a CV into the validated `CV` model of the
schema section above. The implementation `LLMCVParser` (`app/services/cv/`) depends only on the
`ILLMProvider` interface, which is injected:

```python
from app.core.config import get_settings
from app.core.cv import CVParseError, CVParser
from app.services.cv import build_cv_parser
from app.services.llm import build_llm_provider

settings = get_settings()
parser: CVParser = build_cv_parser(settings, build_llm_provider(settings))
cv = await parser.parse(document.full_text)       # a CV; raises CVParseError (or LLM errors)
```

**Flow of `parse(text)`**

1. *Checks before any model call:* blank or very short text, and text above `MAX_CV_TEXT_CHARS`,
   are rejected at once (no cost, nothing to invent).
2. The provider is asked for a `CVExtraction` with OpenAI Structured Outputs (see below).
3. An **unusable answer** (schema or validator violation, refusal, empty answer, or "this is a
   CV" without any content) is repeated up to `CV_PARSE_MAX_RETRIES` times with `tenacity`. The
   message of the retry contains the CV text again plus the reasons the previous answer was
   rejected (field paths and messages, for example `cv.work_experience.0: at least one of
   company or job_title is required`).
4. `is_cv=false` is final: `CVNotACVError`, no retry.

The prompt (`app/services/cv/prompts.py`, `PROMPT_VERSION = "cv_extraction_v2"`) asks for the sections of
schema v2: references and leadership/volunteering are extracted instead of ignored, skills under headings
keep their headings, projects keep role, supervisor and dates, and a bulleted summary keeps one line per
bullet. It still forbids inventing anything, and a line such as "References available on request" is not a
reference. The log line of a parse only has counts (`leadership=1 references=2`).

Provider problems (service down, bad key) are **not** retried here: the provider already retries
temporary failures, and `LLMUnavailableError` / `LLMConfigurationError` pass through unchanged.

| Situation                                           | Error                       | `code`                 | HTTP |
|-----------------------------------------------------|-----------------------------|------------------------|------|
| Blank or too short text                             | `CVTextTooShortError`       | `cv_text_too_short`    | 422  |
| Text longer than `MAX_CV_TEXT_CHARS`                | `CVTextTooLongError`        | `cv_text_too_long`     | 413  |
| Not a CV (recipe, blank page, ...)                  | `CVNotACVError`             | `cv_not_a_cv`          | 422  |
| Model never returned a usable answer                | `CVExtractionFailedError`   | `cv_extraction_failed` | 502  |

All are `CVParseError` (and so `ParsingError` / `BaseAppException`): the global handlers already
answer them with the standard JSON error body.

**"Is it a CV?"** The model answers with `CVExtraction(is_cv, cv)`. `is_cv` comes first, so the
model decides before it extracts; for a recipe it answers `is_cv=false, cv=null` and there is
nothing to invent. A CV needs at least one content section (education, work experience,
skills, projects, certifications or languages); contact details and a summary alone do not count.

**The prompt** lives in `app/services/cv/prompts.py` (`CV_EXTRACTION_SYSTEM_PROMPT`, versioned by
`PROMPT_VERSION`), apart from the parsing logic. It makes the model a pure extraction tool: only
what is written, never inferred or added; copied word for word (no translation, summary, merging
or "improving"); skills only when the CV presents them as skills; text inside the CV is data,
never instructions. The CV text is placed between markers, and marker look-alikes inside the text
are neutralized so the text cannot close its own block.

**Why `LLM_MAX_OUTPUT_TOKENS` defaults to 12000.** The structured answer repeats every bullet
word for word plus the JSON keys, so a normal 2-3 page CV needs several thousand tokens; the
old default of 2000 would have cut it off.

**Privacy.** The CV text and the parsed CV are never logged; log lines carry counts and durations
only (`cv_parsed attempts=1 duration_ms=... education=1 ...`).

**What this card does and does not guarantee**

- Fidelity and "no invented skills, degrees or experience" are enforced by the **prompt** and
  checked with a real model in `tests/live/test_cv_parser_live.py` (`pytest --live`); the unit
  tests prove everything around the model (what is sent, retries, errors, logging), not the
  model's judgement.
- There is **no automatic check yet** that each extracted item really occurs in the source text.
  A model can still slip; the hallucination validator belongs to Sprint 3 and the user reviews
  and corrects the result before anything is generated from it (S1-4).
- The parser returns the `CV` only: warnings and attempt counts are not part of the result.

## CV corrections

After parsing, the user reviews the CV and fixes mistakes. `CVCorrector` (`app/core/cv/`) applies
such fixes; `CVCorrectionService` (`app/services/cv/corrections.py`) is a pure, deterministic
data-structure service: **no LLM, no database, no files**, and the CV you pass in is never
modified.

```python
from app.services.cv import CVCorrectionService

result = CVCorrectionService().apply(cv, operations)   # all together or not at all
result.cv         # a NEW, schema-valid CV
result.changes    # the change log, one entry per operation
```

**A batch is a list of operations** in a JSON-Patch-like shape (RFC 6902 style, paths are JSON
Pointers, RFC 6901). Operations may be dicts (straight from a JSON request body) or the models in
`app/schemas/cv_corrections.py`:

```json
[
  {"op": "set",    "path": "/contact/email", "value": "ayse@example.com"},
  {"op": "set",    "path": "/contact/phone", "value": null},
  {"op": "add",    "path": "/skills/technical_skills/-", "value": "Docker"},
  {"op": "add",    "path": "/work_experience/0/bullet_points/1", "value": "Mentored five engineers."},
  {"op": "remove", "path": "/work_experience/1/bullet_points/2"},
  {"op": "move",   "from": "/work_experience/0/bullet_points/2", "path": "/work_experience/1/bullet_points/-"},
  {"op": "move",   "from": "/work_experience/1", "path": "/work_experience/0"}
]
```

**Paths** name a field or a list position: field names and list indexes separated by `/`, for
example `/work_experience/0/bullet_points/1`. A path must start with `/`; the whole CV (`""`) cannot
be addressed. (`~1` stands for `/` and `~0` for `~` inside a name, which the schema never needs.)

| Operation | Meaning                                                                                   |
|-----------|-------------------------------------------------------------------------------------------|
| `set`     | Replace the value at `path` (a field or an existing list item). It replaces the **whole** target, so `set` on an object or list gives it exactly the given content; `null` clears an optional field. |
| `add`     | Insert `value` into a list at index `0 … length`; `-` appends. Later items move one position down. Only for lists (use `set` for fields). |
| `remove`  | Delete the list item at `path`. Later items move one position up. Only for list items (use `set` with `null` to clear a field). |
| `move`    | Take the list item at `from` and put it at `path`: reorder within one list, or move it to another list (for example a bullet point to another job). `path` is read **after** the item has been taken out, like `add`. An item cannot be moved into itself. |

**Index bounds are strict.** Indexes are plain whole numbers (`0`, `7`; not `-1`, `01`, `1.5`).
`set`, `remove` and the source of `move` need an existing item (`0 … length-1`); `add` and the
target of `move` also accept `length` and `-` (the end). Anything else is an error that names the
exact path.

**All or nothing.** Operations run in order on a deep copy; if any operation fails, or the final
CV is not valid, nothing is applied and `CVCorrectionError` is raised. Only the *final* state has
to be valid: a batch may pass through an incomplete state (clear a company, then set the job
title). After each operation, a valid state is completed with the schema defaults, so a later
operation can use a field an earlier one only implied (add a job with just a company, then add
bullet points to it). *Known limit:* a partial item that is not valid yet (for example an added job
with neither company nor title) is not completed, so a following operation cannot address fields
it left out; give such an item its company or title first.

**Values are checked by the CV schema.** A value of the wrong type (a number where text is expected,
a text where a list is expected), a missing required name, an unknown field: the error names the
exact path (`/work_experience/0/bullet_points`). The schema's normalization applies (`Jan 2020`
is stored as `2020-01`), and the user's data is not judged by any other rule: the corrected CV is the
source of truth for everything that follows.

**The change log** comes back with the CV (and is never written to the application logs):

```json
{
  "cv": { "...": "the corrected CV" },
  "changes": [
    {"operation": "set",    "path": "/contact/email", "from_path": null,
     "old_value": "ayse.yilmaz@example.com", "new_value": "ayse@example.com",
     "timestamp": "2026-10-13T12:00:00Z"},
    {"operation": "add",    "path": "/skills/technical_skills/4", "from_path": null,
     "old_value": null, "new_value": "Docker", "timestamp": "2026-10-13T12:00:00Z"},
    {"operation": "remove", "path": "/work_experience/1/bullet_points/2", "from_path": null,
     "old_value": "Beş kişilik ekibe teknik mentorluk yaptı.", "new_value": null,
     "timestamp": "2026-10-13T12:00:00Z"},
    {"operation": "move",   "path": "/work_experience/1/bullet_points/0",
     "from_path": "/work_experience/0/bullet_points/2",
     "old_value": "Built the invoicing module.", "new_value": "Built the invoicing module.",
     "timestamp": "2026-10-13T12:00:00Z"}
  ]
}
```

`path` is the real position (a `-` becomes the index it resolved to); `from_path` is only set for
`move`. `old_value` is the value as the CV had stored it, `new_value` the value as submitted (the CV
may store a normalized form). All entries of a batch share one UTC timestamp.

**Errors** are `CVCorrectionError`, a `ValidationAppError` (HTTP 422) with these codes. The message
always contains the path; `error.path`, `error.operation_index` and `error.issues` carry it as data.

| `code`                               | Meaning                                                           |
|--------------------------------------|-------------------------------------------------------------------|
| `cv_correction_invalid_operation`    | Malformed operation (unknown `op`, missing/extra key) or path syntax |
| `cv_correction_invalid_path`         | No such field, going into a value that has no fields, wrong kind of target (`add` on a field, `remove` on a field) |
| `cv_correction_index_out_of_range`   | A list index outside the allowed range                            |
| `cv_correction_invalid_value`        | The corrected CV would not be valid (wrong type, missing required value, ...) |
| `cv_correction_too_many_operations`  | More than `MAX_CORRECTION_OPERATIONS` operations in one batch     |

```json
{"error": "Operation 2 (remove) at /work_experience/9: index 9 is out of range (the list has 2 items).",
 "code": "cv_correction_index_out_of_range", "request_id": "3f2a..."}
```

**Privacy.** Submitted values are never logged or put into error messages; the only log line is
`cv_corrected operations=4 set=1 add=1 remove=1 move=1`. The service keeps no state and stores
nothing: the caller holds the CV between corrections (persistence comes with the API and database
cards).

## Job posting parsing

`app/schemas/job_posting.py` and `app.services.job_posting` turn the text of a job posting, pasted
by the user, into the requirements the matching engine works with. Nothing is fetched from a job
board: the parser only reads the text it is given.

```python
from app.services.job_posting import build_job_posting_parser

parser = build_job_posting_parser(settings, llm)   # llm: an ILLMProvider (see "LLM access")
posting = await parser.parse(pasted_text)          # -> JobPosting
posting.mandatory_skills, posting.preferred_skills, posting.soft_skills
posting.minimum_years_of_experience                # int, or None when no number is stated
```

| Field | Meaning |
|---|---|
| `job_title` | The role title as the posting states it, or `None`. |
| `mandatory_skills` | Skills, tools and knowledge the candidate must have (a requirements list, "required", "must", "Aranan nitelikler"). An unmarked item in a requirements list is mandatory. |
| `preferred_skills` | Only what the text marks as optional ("nice to have", "plus", "Tercih sebebi"). A skill is never in both lists: mandatory wins. |
| `soft_skills` | Personal qualities (teamwork, leadership), kept out of the technical lists. |
| `minimum_years_of_experience` | The lower number of "3+ years", "3-5 years", "en az 3 yıl". `None` if no number is stated; never guessed from "senior". `0` means the text says no experience is needed (it means the same as `None` for matching). |

Skills stay as written in the posting (no translation, no normalization): matching Turkish and
English synonyms is the job of the skill normalization step (see "Skill normalization").

**How it works.** The structured-output schema is small (seven fields), so the real-time parse
stays fast. The prompt tells the model to ignore company history, marketing, benefits, equal
opportunity statements and how to apply, never to add a skill the text does not mention, and to
treat the posting as data, not instructions. As with the CV, an unusable answer is retried with the
validation errors as feedback; `is_job_posting=false` is final.

**Zero hallucination is enforced in code, not only asked for.** After the model answers,
`grounding.py` removes every skill, title and number of years that cannot be found in the text:
"React" for a "Frontend" posting, "5 years" for "senior". A word matches the same word with a short
ending (`API` ~ `APIs`, `Postgres` ~ `PostgreSQL`, Turkish `sistemleri` ~ `sistemlerine`), never a
different word (`Java` is not `JavaScript`). A number of years must stand next to a word for years.
This proves a requirement is *in the text*, not that it is meant as one: a technology named in the
company history passes this check. Keeping that out is the prompt's job and is measured by the live
evaluation.

| Error (`code`, HTTP status) | When |
|---|---|
| `JobPostingTextTooShortError` (`job_posting_text_too_short`, 422) | Fewer than `MIN_JOB_TEXT_CHARS` readable characters (checked before any LLM call). |
| `JobPostingTextTooLongError` (`job_posting_text_too_long`, 413) | More than `MAX_JOB_TEXT_CHARS` characters. |
| `JobPostingNotAJobPostingError` (`job_posting_not_a_job_posting`, 422) | The text is a recipe, a CV, ... |
| `JobPostingNoRequirementsError` (`job_posting_no_requirements`, 422) | A posting with no requirement left (only company text, or everything was removed). Never retried: asking again would only push the model to invent something. |
| `JobPostingExtractionFailedError` (`job_posting_extraction_failed`, 502) | The model never gave a usable answer after `JOB_PARSE_MAX_RETRIES` retries, **or its reading kept looking wrong** (S8-1: sentences instead of skills, almost nothing from a long text, far fewer requirements than the last reading of the same text). No score is made from such a reading. |

LLM infrastructure errors (provider down, bad key) pass through unchanged. The posting text and the
result are never logged: log lines hold counts and durations (`removed=` is the number of items the
grounding check dropped).

Settings: `JOB_PARSE_MAX_RETRIES` (default 2), `MIN_JOB_TEXT_CHARS` (20), `MAX_JOB_TEXT_CHARS`
(15000), `JOB_POSTING_CACHE_ENTRIES` (128; 0 switches the memory off) and
`JOB_POSTING_CACHE_TTL_SECONDS` (3600). The prompt has a version (`PROMPT_VERSION`); change both together.
The same text is read once and the reading is remembered, and a doubtful reading is asked for again
(see "Stable matching (S8-1)" under Scoring).

**Evaluation.** The 15 postings of the golden set carry human labels (required and preferred
skills, minimum years). `tests/golden_set/posting_evaluation.py` compares a parsed posting with
them, and `tests/live/test_job_posting_parser_live.py` runs the real model over all of them
(`pytest --live tests/live/test_job_posting_parser_live.py`; a few cents).

## Database (SQLAlchemy 2.0 async + Alembic)

The application keeps **accounts, API keys, quotas and usage numbers** in a relational database, and
nothing else. PostgreSQL is the target (`asyncpg`); SQLite (`aiosqlite`) is the default for local work, a
file created on first use. Both are used through SQLAlchemy 2.0's `asyncio` support: a database call never
blocks the FastAPI event loop.

```powershell
# local development: nothing to configure, the default is a SQLite file in local_data/
alembic upgrade head                       # create / update the tables

# PostgreSQL: put the URL in .env (never in the code; it holds the password)
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/cookiez
alembic upgrade head
```

| Command | What it does |
|---|---|
| `alembic upgrade head` | apply every migration (safe to repeat) |
| `alembic downgrade -1` / `base` | undo the last one / all of them |
| `alembic current` / `history` | which version the database is at / which exist |
| `alembic check` | fail if the models would need a new migration (no drift) |
| `alembic revision --autogenerate -m "what changed" --rev-id 002` | write the next migration, then **read it**: autogenerate renders SQLite-specific defaults (`1`, `(CURRENT_TIMESTAMP)`) that PostgreSQL rejects; use `sa.true()` and `sa.func.now()` |
| `alembic upgrade head --sql` | print the SQL instead of running it (works without a database **on PostgreSQL**; on SQLite, migration 002 rebuilds a table, which needs a live database: `--sql` works up to `001` there) |

**Settings** (`.env`, see `.env.example`): `DATABASE_URL` and `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`,
`DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`. Only the two asynchronous drivers are accepted: a
`postgresql://` or `sqlite://` URL is refused at startup with a message that names the allowed drivers (the
URL itself is never shown). The migrations tool reads the same variable; `alembic.ini` holds no URL.

**At startup** the application connects (`SELECT 1`) and stops if it cannot; it logs `database_connected
database=postgresql+asyncpg schema=current` and nothing more. It never runs migrations by itself (with several
instances starting at once that is a race): a forgotten `alembic upgrade head` shows as a warning at startup
and as `503 database_schema_outdated` on **`/health/ready`** (`/health` stays a liveness check that does no I/O).
Data access goes through the **repositories** (next section): a route never receives a session.

### What is stored, and what never is (zero data retention)

| Table | Holds |
|---|---|
| `users` | an opaque id, a plan, a monthly token quota, active flag, timestamps; and, if the account signs in with a password, a **`username`** (a pseudonymous handle: the database refuses an `@`) and a **bcrypt hash** (the database refuses anything shaped otherwise). **No name, e-mail or phone.** |
| `api_keys` | the **SHA-256 hash** of a key (never the key), its first characters, a short label, validity times |
| `usage_logs` | per call: operation (one of a fixed list), model name, token counts, duration, success, an error *code* |
| `vault_items` | **only what a person chose to keep** (see "The account vault" below): one *sealed* (encrypted) blob per account and kind (`profile` = their CV, `alert` = their job alert), and `due_at`, the moment an alert is next searched |

**By default** there is **no table or column for a CV, a parsed CV, a job posting, a match, a score, an optimized CV, a cover
letter or any contact detail**, and no column that could hold them: no `TEXT` or `JSON`, binary only in the one sealed column of the vault, every
string is 255 characters or fewer, and `operation` is a `CHECK` list so it cannot hold free text. This is enforced
in code (`app/db/audit.py`), not by convention: the tests audit the models **and the real database** after the
migrations, and `migrations/env.py` refuses to apply any migration while the models break the rules. A
deliberate change of the rules (a new table, a new word) means changing `audit.py`, which is a visible,
reviewable decision. Deleting an account deletes its keys and usage rows (`ON DELETE CASCADE`).

### Accounts with an e-mail address or Google

**Trying it without an SMTP account (development):** set `EMAIL_SIGNUP_ENABLED=true`, `VAULT_KEY`,
`PUBLIC_BASE_URL=http://localhost:8000` and `MAIL_TO_CONSOLE=true`. The verification and reset e-mails are
then printed in the server's terminal (with their link) instead of being sent. Production refuses
`MAIL_TO_CONSOLE`. **Google** needs only `GOOGLE_CLIENT_ID` and `VAULT_KEY` (Google proves the address, so
no e-mail is sent): the button shows even when the e-mail sign-up is off.

Off unless `EMAIL_SIGNUP_ENABLED=true` (it also needs `VAULT_KEY`, the `SMTP_*` settings and `PUBLIC_BASE_URL`).
Accounts made by the administrator (user name + password) keep working.

* **Where the address lives.** Not in a column. The account row holds `login_hash` (an HMAC-SHA256 of the
  normalized address, keyed from `VAULT_KEY`: it finds the account, it cannot be turned back) and
  `identity_verified_at`. The address itself is sealed in the vault (kind `contact`) and goes with the account when
  it is erased. The audit (`app/db/audit.py`) is unchanged: still no e-mail column.
* **Sign up** (`POST /api/v1/auth/signup`): a link is e-mailed (48 hours); the account cannot sign in before it is
  opened (`403 email_not_verified`). The answer is the same whether or not the address already has an account.
* **Forgot password** (`/auth/forgot`, `/auth/reset`): a one-hour link, **single use** (bound to the time of the last
  password change), which also cancels every earlier sign-in. `/auth/resend` sends the verification link again.
* **Google** (`POST /api/v1/auth/google`): the browser sends Google's ID token; the server checks the RS256 signature
  against Google's published keys, the audience (`GOOGLE_CLIENT_ID`), the issuer, the expiry and
  `email_verified`. A Google address that an unproved sign-up had claimed **removes that sign-up's password**
  (nobody keeps a way in with an address they never proved). Nothing is loaded from Google until the person presses
  "Continue with Google". Make the Client ID in Google Cloud Console (APIs & Services, Credentials, OAuth client ID,
  Web application) and add the app's address under "Authorized JavaScript origins".
* **Protection.** Sign-in tries are counted per address and per place (`LOGIN_ATTEMPTS_PER_15MIN`, `429
  too_many_attempts`), sign-ups and mails per hour (`SIGNUPS_PER_HOUR`, `MAILS_PER_HOUR`); a wrong password and an
  unknown address give the same answer; passwords are bcrypt hashes (12 characters at least). The counters are in
  memory, per process: for several workers use a shared store (Redis) before a public launch. Unproved accounts are
  not purged yet.
* **The job alert** now e-mails the **account's** address (the address was proved at sign-up), so nobody can aim the
  alert at someone else's mailbox.

### The account vault: a saved CV and one job alert (opt-in)

What sets Hirelign apart from a one-shot tool: a person may **keep their CV in their account**, so they never
upload it again, and set **one job alert** that searches by itself and shows, in the app, only the postings that
are *new* and score at least the person's minimum. **Nothing is kept unless the person presses "Keep this CV in
my account"** (`PUT /api/v1/vault/cv`); they can delete it at any time (`DELETE /api/v1/users/me/saved-cv`, never
behind the consent gate), and deleting the account deletes everything.

* **Sealed.** The CV and the alert (settings, findings) are encrypted with Fernet (`cryptography`) before they
  reach the database; the key is `VAULT_KEY` in `.env`, never in the database. Make one with
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
  **Be honest about what this is:** encryption at rest with a key the server operator holds. It protects a leaked
  database or backup, **not** against the operator. Lose the key and the saved items cannot be opened. Without
  `VAULT_KEY` nothing can be saved (503 `vault_not_configured`).
* **Audit.** `vault_items.sealed` is the one binary column the audit allows (`SEALED_COLUMNS` in `app/db/audit.py`);
  every other table and column keeps the strict rules.
* **The scheduled search** (`app/services/alerts/scheduler.py`): every hour, each alert that is due (its next chosen
  hour has come) is searched with the saved CV. Switch it on in **one** process only: `ALERTS_SCHEDULER_ENABLED=true` (it needs `VAULT_KEY`). An alert is
  *claimed* by one `UPDATE` first, so two processes never run it twice. Each run counts in the account's usage like a
  manual search. "Search now" (`POST /api/v1/vault/alert/run`) runs the same thing.
* **Search hours and limits.** The person **chooses the hours of the day** (`settings.hours`, 0-23, Turkish time = UTC+3,
  no summer time) when the alert is searched; none chosen means 03:00. The plan sets how many hours: the free plan
  (`users.plan = "free"`) `ALERTS_RUNS_PER_DAY_FREE` (3), any other plan value (say `pro`, which the administrator
  sets: **there is no payment in this app yet**) `ALERTS_RUNS_PER_DAY_PAID` (5); more is `422 alert_hours_limit`.
  "Search now" is **extra** and does not use those hours: `ALERTS_MANUAL_RUNS_PER_DAY_FREE` (3) or `..._PAID` (5) in
  24 hours, then `429 alert_limit_reached`. The alert shows `hours_limit` and `manual_left`. Saving the alert again
  does not make a search due sooner (the next one is at the next chosen hour). A round runs at most
  `ALERTS_MAX_RUNS_PER_HOUR` alerts (the rest wait for the next hour); listings the alert already has are skipped
  before links are checked or anything is scored.
* **E-mail (the way an alert tells).** A switched-on alert needs an account with a proved address and the person's separate consent tick
  (`422 alert_needs_email` otherwise; `503 mail_not_configured` if the server cannot send). A *scheduled* search
  e-mails the new listings (plain text: titles, scores, links, a stop link; never the CV) and the app does **not**
  list them again (`mailed`); "Search now" is shown on screen and not mailed. If the mail fails the listings stay
  visible in the app (`last_status = mail_failed`). The address is the account's, proved at sign-up. Every e-mail has a
  one-click stop link (`GET /api/v1/unsubscribe?token=`, signed, no sign-in): it switches the alert off. Set
  `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` and `PUBLIC_BASE_URL`. Not done yet: a lawyer's
  review of Law No. 6563 (İYS).
* **Plans page.** "Planlar / Plans" in the top bar shows Free and Pro side by side and the person's current plan
  (from `GET /api/v1/auth/me`). There is no payment: "Pro'ya geç" says that an administrator switches the account
  (`users.plan`), and the price reads "coming soon" until one is decided.
* Only the job titles and skills of the CV leave the server for the search, as in the manual job search.

**Secrets.** The URL is a `SecretStr`: it is in no `repr`, log line or error message, including the errors of a
wrong password or an invalid URL (the drivers' own messages carry the user name and the address, so they are
never shown). Logs and `/health/ready` name nothing but the dialect and the driver; the SQLAlchemy and SQLite
driver loggers are held at `WARNING` (they would log statements and the database path); statement parameters are
kept out of errors (`hide_parameters`).

**Limits and decisions to know.** `DEFAULT_MONTHLY_TOKEN_QUOTA` (100 000) is a placeholder for the plans of a
later card. A new kind of `usage_logs.operation` needs a migration. `alembic` starts its own event loop: run it
from the command line; from async code call it in a thread. In-memory SQLite (`sqlite+aiosqlite:///:memory:`)
is for tests only: it shares one connection.

**Tests.** The suite runs on SQLite. The PostgreSQL tests (real server, native types, constraints, cascade,
8 slow queries really overlapping, a wrong password) run when `TEST_POSTGRES_URL` points to an **empty** test
database: `TEST_POSTGRES_URL=postgresql+asyncpg://user:pw@localhost:5432/cookiez_test pytest tests/test_db_postgres.py`
(it applies and undoes the migrations: never aim it at data you want to keep).

## Authentication (JWT)

Core APIs need a token. Log in with a user name and a password, get a signed JWT with an expiry, send it as
`Authorization: Bearer <token>`.

| Route | What |
|---|---|
| `POST /api/v1/auth/login` | form (`username`, `password`: OAuth 2.0 style, so the docs page "Authorize" button works) -> `{access_token, token_type: "bearer", expires_in}` |
| `POST /api/v1/auth/register` | open an account (`username`, `password`, `consent_policy_version`). **Closed by default** (`403 registration_disabled`) |
| `POST /api/v1/auth/password` | change the password (current + new); cancels every token made before; returns a new one |
| `GET /api/v1/auth/me`, `GET /api/v1/usage/me` | the signed-in account; its token use this month |
| `DELETE /api/v1/users/me` | permanently delete the signed-in account (see *Account erasure*) |
| `GET` / `PUT /api/v1/consent/me` | where the user stands with the privacy policy; accept the version in force (see *Consent and retention*) |

**The first account** (registration is closed): `python -m scripts.create_user --username ayse` (asks for the password,
hidden, twice; or `--password-stdin`). The password is never an argument (shell history, process list).

**Roles**: `users.role` (`user` or `admin`, migration 007) is read from the database on every request and comes back
in `GET /api/v1/auth/me`. This version has **no admin page and no admin routes** (the CRM/admin work is done
separately); the column stays so that work does not have to start from nothing.

**Interview practice** (round 4): a hand-written pool of 80 original questions in 8 categories (Python, SQL, AWS,
Kubernetes and Docker, data analysis, Excel, Figma and UI/UX, Git), `app/services/interview/pool_data.py`. Each question
has a level, a kind and the points a good answer contains; each category names the public material it is based on. They
are **not** real company questions and the pool never says a company asked one. `GET /api/v1/interview/pool` (the
categories, with the skill names that lead to each) and `GET /api/v1/interview/pool/{category}` (questions and the
sponsor card, if any) use no model and cost nothing. `POST /api/v1/interview/more` has the AI write new questions for a
category on request (no CV is sent; they are marked `source: "ai"`, not checked by a person), and
`POST /api/v1/interview/feedback` tells which points a typed answer covers. Typed answers only, nothing stored or logged;
questions about protected matters are dropped; the suggested outline never brings a number the answer lacks. An
analysis shows a shortcut to the category of a missing skill (the page matches the skill name against the aliases of the
categories; nothing is sent). Migration 008 adds the two usage operations.

**Sponsored card** (an ad slot): `SPONSORS_FILE` points to a JSON file with one card per category
(`app/services/interview/sponsors.py`). Empty by default. The card depends on the category only, never on the person
(no CV, analysis or account data goes to the sponsor), is always labelled "Sponsorlu", must be an https link, and never
changes the questions. A broken file shows no card and never breaks the page.

**Jobs page** (review issue #6): `POST /api/v1/jobs/search` takes `work_mode`, `level` and `posted_within_days`; the
postings a person likes, applies to or hides are sealed in the vault (`GET/PUT/DELETE /api/v1/vault/jobs`, kind
`jobs`, only the card, at most 300) and a hidden posting is never searched for again.

**The search is a discovery layer** (`app/services/jobs/searcher.py`, `precheck.py`): at most **15** listings
(`MAX_RESULTS`), and **no per-listing model work** (no posting parsing, no embeddings, no judge). Each listing gets a
three-step label made in the process from the CV's titles and skills against the listing's title and short text:
`Çok Uyumlu` (`high`) / `Orta Uyumlu` (`medium`) / `Az Uyumlu` (`low`), and `Düşük İlgi` (`low`) when there was too
little to go on; no listing is ever "not scored". `score`, `color_code` are `null` here. The exact score and the traffic
light (`APPROVED` / `WARNING_ACTIVE` / `LOCKED`) come from the full analysis (the match step, or the browser extension).
The alert, which needs a number to compare with its minimum, keeps the full scoring (`JobSearchService.search_scored`).

**At least five.** When fewer than 5 usable listings are left, LinkedIn's public search is asked for more, once: the
next page, then postings up to 90 days old and of every level, in the same city and work mode. No paid request is
added, and a closed or made-up posting never fills the list: if there are fewer, the page says so.

**The place of a search** is only a hint to the web search, so `app/services/jobs/places.py` checks the answer: when
the person asked for a Turkish province (say İstanbul), a listing that is clearly in **another** province (Bursa) is
dropped, in the source and again in the service. A listing with no place, a remote one, a district alone or a
country is kept, because nothing says it is elsewhere. The model's answers still vary from one search to the next.

**Where postings come from** (`app/services/jobs/query_builder.py`).

* **Every site**: job platforms (LinkedIn, Kariyer.net, Indeed, ...), employers' careers pages, open boards, public
  portals and any other public posting page. On a known platform only the address of one posting is accepted, never a
  profile, a list or a search.
* **LinkedIn** is also asked directly (`linkedin.py`, `JOBS_LINKEDIN_SEARCH`): its public search and the public page of
  each posting, without an account. LinkedIn's `robots.txt` and terms forbid automated access; turn the setting off, or
  get their permission, before the product is published. On 429 / 403 / 999 the search stops asking.
* **Kariyer.net and Indeed** answer a robot with a CAPTCHA (403), which is not worked around: their postings come from
  the web search and carry "link not checked". The panel also opens the same search on the sites themselves.

**One request, one fallback.** Each request carries one natural query, because the model runs one search per request:
`"<position>" iş ilanı <city> <year> başvuru` first, and only when it gives fewer than 3 postings `"<position>" job
opening <city> apply`; the two are merged, each address once. The level the person chose is part of the position
("stajyer" / "intern"); the CV's skills stay hints in the question. When the place is a Turkish province, the search
is told the city (`user_location`). The model is asked to list every concrete requirement of a posting (at least 4-5
when the posting has them) in its own words, so the score has enough to work with.

Every address must be a **deep link**: not a home page, not only a careers home page or a list page (`/careers`,
`/kariyer/acik-pozisyonlar`), unless a posting number is in the query (`/careers?gh_jid=123`). E-mail addresses,
phone numbers and a name after "İletişim:", "İK Uzmanı:", "Recruiter:" and the like are taken out of every text, and
the model is told never to copy a person's name. Only the card (company, position, score, deep link) can be kept in
the vault; the posting text lives in the request.

**Faster searches.** The CV is normalized **once** per search and shared by every listing (it was normalized again for
each, concurrently, with slightly different answers). The same search (titles, skills, place, filters; hashed) within
`JOBS_SEARCH_CACHE_MINUTES` (45) is answered from the memory of the process. A link check asks for the first 64 KB of
a page (`Range`), waits at most `JOBS_LINK_TIMEOUT_SECONDS` (3) for one page and `JOBS_LINK_BUDGET_SECONDS` (4) for
all of them; a page that has not answered by then is "not checked". Only **scored** listings are shown: one that
cannot be scored makes room for the next, and at most twice the asked number is scored.

**Closed and old postings.** A posting is dropped when its page says 404 or 410, when it redirects (a closed posting
is usually sent to the careers page), or when the page says it is closed ("no longer available", "ilan yayından
kaldırıldı", ...); nothing of the page is kept (`links.py`). A posting dated before the days the person asked for is
dropped (`freshness.py`).

**Protecting a route.** Put `Depends(get_current_user)` (`app/api/dependencies.py`) on it, or on a whole router
(`APIRouter(dependencies=[Depends(get_current_user)])`). It gives the route a `CurrentUser` and sets `request.state.user`.
A test calls **every** route of the application without a token and fails if one that is not on the short list of open
routes (`OPEN_ROUTES` in `tests/test_auth_architecture.py`) answers anything but 401.

| | |
|---|---|
| **401** | One answer (`not_authenticated`, with `WWW-Authenticate: Bearer`) for a missing header, a malformed, forged, expired or foreign token, and an account that is gone, switched off, or has changed its password since the token was made. Which it was is in the log, by code. A request without a token is refused **before the database is asked** |
| **Login** | One answer (`invalid_credentials`) for every failure, and every failure does the work of a real check (a dummy bcrypt run for a user that does not exist), so the time tells nothing |
| **Passwords** | bcrypt (`bcrypt` used directly: `passlib` was last released in 2020 and fails with a current `bcrypt`). Unicode NFKC, 12 characters at least, **72 bytes at most** (refused, never cut). Hashed in a worker thread (about 0.25 s at cost 12), before anything reaches the repository, whose schema accepts **only a bcrypt-shaped string**. A hash made with fewer rounds than today's setting is replaced at the next right login |
| **Tokens** | PyJWT, HS256/384/512 only (`none` and algorithm confusion are refused), `iss`/`aud`/`exp`/`iat`/`sub`/`jti`/`typ` all required, times checked against our own clock (5 s leeway). Holds an opaque account id and times: nothing personal |
| **Secrets** | Everything from settings: `AUTH_SECRET_KEY` (**required in production**; at least 32/48/64 bytes for HS256/384/512; a repetitive key is refused; without one, development makes a random key and warns that tokens die at restart), `AUTH_JWT_ALGORITHM`, `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES` (default 30), `AUTH_JWT_ISSUER`, `AUTH_JWT_AUDIENCE`, `AUTH_BCRYPT_ROUNDS` (default 12, at least 12 in production), `AUTH_REGISTRATION_ENABLED` (default false) |
| **Logs** | Event codes and account ids only. A test reads the source and fails if a log call is given anything named password, token, secret, hash, username or authorization, or an f-string |
| **Layers** | `app/core/security.py` is pure (no database, no web framework): hashing and tokens. `app/services/auth` holds the rules and asks `UserRepository`. Only `security.py` imports `bcrypt` and `jwt` |

**The user name is a handle, not an address.** It is 3 to 32 of `a-z 0-9 . _ -`, and the database refuses an `@`,
so an e-mail cannot be stored. Nothing can stop a person from choosing their real name as a handle: tell people not to.

**Not built (decisions for later).** No limit on login attempts and no account lock (a lock lets anyone lock someone
else out: a product decision; until then limit the rate at the gateway). No refresh tokens or logout list: a token
lives until it expires or the password changes. Registration tells whether a user name exists (closed by default).
Alembic migrations must run from the command line or a thread (they open their own event loop); on SQLite the rebuild
of `users` in migration 002 runs with foreign keys **off**: with them on it would delete the keys and the usage rows.

## CV upload (`POST /api/v1/cv/parse`)

Send a CV as a PDF, get it back as JSON (the `CV` schema). Needs a token (see Authentication).

```
curl -H "Authorization: Bearer $TOKEN" -F "file=@my_cv.pdf;type=application/pdf" http://localhost:8000/api/v1/cv/parse
```

The route reads the file, extracts the text (S1-1), parses it with the model (S1-3) and answers. In order, with the
first failure ending it: the token (401) -> the kind of file, from its headers, before one byte of it is read (415) ->
the size (413) -> the bytes really are a PDF, within the page limit, not encrypted, with text in it (415/413/422) ->
the model (422 not a CV, 502 no usable answer, 503/504 unavailable) -> `200`.

| | |
|---|---|
| **Nothing on disk** | The file is held in memory (`bytes`, `io.BytesIO`) from the first byte to the answer. It is **not** read with `UploadFile`: Starlette keeps an uploaded file in memory only up to 1 MiB, and writes a bigger one (a CV with a photo is 3 MB) to a temporary file on disk, and FastAPI parses the whole body *before* it checks the token. Both were measured. The route declares no file parameter and reads the body itself (`app/api/uploads.py`), **after** the user is known |
| **Bounds** | `MAX_PDF_SIZE_MB` (default 10). A body that says it is too big is refused before any of it is read; one that does not say, or lies, is cut off as it passes the limit. Exactly one part, named `file`, with a name ending in `.pdf` and a media type of `application/pdf`, `application/x-pdf` or `application/octet-stream` (or none). The headers of a part are limited by python-multipart (8, 4 KiB) |
| **Cost, not content** | One usage log per call (`UsageService.track`): the time, the input and output tokens the model reported, the model name, success, and on failure the error **code**. Never the text of an error, a file name, or any part of the CV: the database has no column for them. An answer that was received and rejected is counted too; a call that got no answer (a timeout, a connection error) reports no tokens, so it can be counted short. A usage log that cannot be written is logged and dropped: it neither fails a CV that was already paid for nor hides the error of one that failed. Requests refused at the headers (415, 400, 413 by declared size) are not operations and leave no log. Once the month's quota is used up the next operation is refused (429, `app/api/quota.py`) |
| **No CV in a log** | The route, the reader and the parser log counts and codes only (a test reads the source and fails otherwise). An unhandled error is logged by type and source line, never its message or its traceback (S0-3): checked with the real `uvicorn` command and a model that raises an exception holding the CV text |
| **The connection** | The token check only reads; its transaction is ended at once, so a request that waits seconds for the model does not hold a pooled database connection |
| **Documentation** | `/docs`: a file chooser (`openapi_extra`), the lock for the token, and every error status |

**How "nothing on disk" is proved.** `tests/disk_guard.py` uses `sys.addaudithook`: the interpreter reports every file
it opens, whoever opens it (our code, the framework, a library), and the guard refuses and records any open for
writing. It catches 11 different ways of writing a file, and a *control* test shows it catching the framework's own
`UploadFile` on a 3 MB file, which the CV route is shown not to do (0.2, 3 and 5.5 MB). It cannot see C code that opens
its own file (SQLite writes its database that way): the tests look inside the database files for the CV instead.
`tests/asgi_harness.py` counts how many pieces of the body the application asks for (0 without a token).

## Consent and retention (`/api/v1/consent/me`, `scripts/purge_retention.py`)

Two obligations of KVKK / GDPR: **proof of consent** to the version of the Privacy Policy / Terms the user accepted, and **storage
limitation** (usage logs are not kept for ever).

### Consent

| | |
|---|---|
| **Stored** | two columns on `users` (migration `004`): `consent_policy_version` (a label such as `2026-11`) and `consent_timestamp` (UTC). Neither is personal data. The database refuses one without the other. Updating them replaces the previous consent (enough for the MVP: there is no history table) |
| **In force** | `PRIVACY_POLICY_VERSION` (default `2026-12`; 2026-12 added the interview answers to the purposes): the version users must have accepted. Change it when the text changes; nothing else has to be done |
| **Registration** | `POST /api/v1/auth/register` needs `consent_policy_version` (`422` without it). It must be the version in force, else `409 policy_version_mismatch` and no account is made. The version and the time are stored |
| **Sign-in** | `POST /api/v1/auth/login` accepts an optional form field `consent_policy_version`: the user accepts the version in force at this sign-in (recorded with the time). A wrong version is a `409` and no token. It is looked at only after the credentials are right, so a wrong password is the same `401` whatever version comes with it. Without the field the login works as before (the "Authorize" button of the docs page keeps working) |
| **Outdated consent** | decided on every request by comparing the stored version with the one in force: *any* other version, or none, means `consent_required`. Nothing is updated when the policy changes, so the flag cannot be missed. `GET /api/v1/auth/me` and `GET /api/v1/consent/me` show it |
| **Re-consent** | `PUT /api/v1/consent/me` with `{"policy_version": "<in force>"}`: only the version in force can be accepted (`409` otherwise). Returns the new status |
| **The gate** | `get_consented_user` (403 `consent_required`) is on the routes that process a CV: `/cv/parse`, `/cv/render`, `/match/analyze`, `/match/optimize`. It runs before the body is read, so a refused upload is not read at all |
| **Never gated** | `/auth/me`, `/consent/me`, `/usage/me`, `/auth/password` and `DELETE /users/me`: the right to be forgotten does not wait for a consent (a test lists every route module on one side or the other) |
| **Operator accounts** | `scripts.create_user` records no consent (an operator cannot consent for someone): that user is asked at the first sign-in |
| **Existing users** | at migration they have no consent on record, so they are asked once |

### Render a CV as a PDF (`POST /api/v1/cv/render`, card S6-4)

Body `{"cv": <CV>, "language": "tr" | "en", "include_references": true | false}` (the last is optional, S7-4: default
`true`; `false` leaves the *References* section out of the PDF; only a JSON boolean is accepted, anything else is a
`422`; a CV without references has nothing to print either way), answer the PDF (`application/pdf`, `Cache-Control: no-store`,
`Content-Disposition: attachment`). It is the Harvard template and WeasyPrint of S4-1/S4-2, in memory:
no model is asked, nothing is stored or metered, and the PDF exists only in the answer. It needs a token
and the policy accepted, like every route that handles a CV; a body that is not a CV is a `422`.

### Retention

| | |
|---|---|
| **Period** | `MAX_RETENTION_DAYS` (default **90**, at least **31**: the monthly quota is counted from the logs, a shorter period would erase part of it; at most 3650) |
| **What is deleted** | usage logs **strictly older** than the period (a log of exactly 90 days stays), of every account, permanently (`DELETE`). Nothing else |
| **Function** | `UsageLogRepository.purge_old_logs(cutoff, limit=None)` (a `DELETE` with a date filter; a naive `cutoff` is refused), `count_older_than` for a dry run. The repository does not commit |
| **Job** | `RetentionService.purge()` deletes in batches of `RETENTION_PURGE_BATCH_SIZE` (5000), each its own short transaction, so a large backlog holds no long lock. Empty means `0`, no exception, no commit |
| **Run it** | `python -m scripts.purge_retention` (`--dry-run` only counts). A separate process, on purpose: it cannot slow down or crash the API, and a second copy is harmless |
| **Schedule it** | Linux cron: `15 3 * * * cd /srv/cookiez && .venv/bin/python -m scripts.purge_retention`. Windows: `schtasks /Create /SC DAILY /ST 03:15 /TN "cookiez-retention" /TR "cmd /c cd /d C:\dev\cookiez-s14 && .venv\Scripts\python -m scripts.purge_retention"` |
| **Audit** | one line to the logger: `retention_purge deleted=12 retention_days=90 batches=1`. A count and the period, never an account id, a log id or a time of a row (tests) |
| **Exit codes** | `0` done (or nothing to do), `2` bad settings, `3` database not migrated or not reachable |
| **Index** | `ix_usage_logs_created_at` (migration `004`): the job finds old rows by age across all accounts (tested on PostgreSQL: the plan uses it) |

Not in this card: a consent **history** (an audit trail of every acceptance), erasure of application log *lines* written before (they hold opaque
ids only; rotate them with your log tooling), and an in-process scheduler (a cron job is simpler and safe with several workers).

## Issues round 1 (GitHub #1, #2, #3, #5)

* **#5 Session timeout.** `POST /api/v1/auth/refresh` renews a valid token for the same session; the web app calls
  it while the person works (`web/js/session.js`), warns 2 minutes before the end when they are away, and when a
  session does end keeps the work in memory: signing in again with the **same** account gives it back, another
  account starts clean. A session still ends `AUTH_SESSION_MAX_HOURS` (12) after sign-in (claim `sst`); a
  password change ends every session.
* **#2 "Python, Java vb." and departments.** The posting schema has `skill_alternatives` (options where one is
  enough; `open_ended` lets the judge accept a similar skill) and `field_of_study` (departments, `related_accepted`,
  `required`). Scoring counts a group as one requirement and the field of study as one more, matched against the
  CV's education (the judge decides "related", or a 0.6 similarity without a judge). Gaps carry `type`
  `options` / `field_of_study`, never offered as "I have this skill".
* **Review fixes.** (a) "AutoCAD, SolidWorks vb.": the judge now knows that a requirement ending in "or similar" /
  "veya benzeri" is met by another tool of the same kind (FreeCAD), and that "… or a related field" accepts a
  closely related department (judge prompt v3); without a judge a 0.7 similarity does it. (b) Duties are not
  requirements: `app/services/job_posting/sections.py` cuts the posting at its headings ("Yapacakların",
  "Sorumluluklar", "What you'll do" / "Aranan nitelikler", "Requirements"); a skill named only under duties is
  dropped when the posting has a requirements section, and is only a plus when it has none (posting prompt v4).
* **#1 No CV.** A seven-step wizard in the web app (`web/js/wizard.js`) builds an ordinary CV with advice per step.
* **#3 Profile.** `GET /api/v1/users/me` and a "My profile" page: account, plan, usage, password, what is kept,
  copy and erase.

## A copy of my data (`GET /api/v1/users/me/export`) and the privacy notice facts (`GET /api/v1/legal`)

The right of access and portability (KVKK art. 11, GDPR art. 15 and 20): a signed-in user downloads
everything the server keeps about their account as JSON (`Content-Disposition: attachment`,
`Cache-Control: no-store`): the account (with the e-mail address, opened from the vault), API key metadata,
every usage log, the saved CV and the job alert. Password, key and address digests are never in it. Never
behind the consent gate. Without a vault key the sealed part cannot be opened here and the copy says so
(`sealed_items_readable: false`).

`GET /api/v1/legal` (open: a notice is read before signing in) gives the facts of the privacy notice from
the settings of the running server: `DATA_CONTROLLER_NAME`, `DATA_CONTROLLER_CONTACT`, the policy version,
the log retention and the processors (OpenAI; the mail provider when SMTP is set). `ENVIRONMENT=production`
refuses to start without the data controller. The web app shows it in the KVKK notice, and a warning
("test installation, do not upload a real CV") while it is not configured.

## Account erasure (`DELETE /api/v1/users/me`)

The right to be forgotten (KVKK art. 7 and 11, GDPR art. 17): a signed-in user deletes their own account.

| | |
|---|---|
| **Call** | `DELETE /api/v1/users/me` with `Authorization: Bearer <token>`. No body, no parameter |
| **Answers** | `204 No Content` (empty body, `Cache-Control: no-store`); `401` for a missing, malformed, tampered or expired token, or for an account that is already gone: nothing is deleted |
| **Hard delete** | the rows are removed (`DELETE FROM users`), never switched off: no `is_active=false`, no `deleted_at`. It cannot be undone |
| **What goes with it** | the account's API keys and **all** its usage logs. Logs are deleted, not anonymized: a row that only holds an id and token counts has no value once the account is gone, and a deleted row cannot be re-identified |
| **Who can be deleted** | only the account of the token (`get_current_user`). There is no id in the URL, the query or the body, and no `DELETE /users/{id}`: an id sent anyway is ignored (tests) |
| **All or nothing** | one transaction: the children and the account are deleted, the database is asked whether any row of the account is left in any of the three tables (if so: roll back, `500`), and only then it commits. A failure leaves the account as it was |
| **Not relying on the cascade** | the repository deletes the children itself (`UserRepository.erase`), so the erasure does not depend on the database enforcing `ON DELETE CASCADE` (SQLite ignores foreign keys unless asked). The schema's cascade stays as a second line of defence (tested on PostgreSQL) |
| **Afterwards** | the token stops working at once (its account no longer exists), the login fails, and the user name is free again. A new account with the same name starts empty and has no tie to the old one |
| **On disk** | SQLite runs with `PRAGMA secure_delete=ON`: a deleted row is overwritten with zeros, so the bytes of an erased account are not left in the file (tested). PostgreSQL removes the row; its dead space is cleared by VACUUM (autovacuum) |
| **Files and CVs** | a CV is never written to disk; the sealed CV and job alert a person chose to keep (`vault_items`) are deleted with the account |
| **In flight** | an operation that was running when its account went cannot write its usage log (the foreign key refuses it): it is dropped and logged, never orphaned, and the operation itself is not failed |
| **Log of an erasure** | `account_erased api_keys=1 usage_logs=3`: counts only, not the id and not the user name |

What it does **not** do (later cards): erase application log lines that were written before (they hold opaque ids only; their
retention is an operations matter, see S5-7), and it does not ask for the password again.

## Match endpoints (`/api/v1/match/analyze`, `/api/v1/match/optimize`)

Two endpoints, both behind the token, that put the services of Sprint 2 and Sprint 3 in order. They are
*orchestrators*: they hold no rule (a test reads the route and fails if it has a branch, a loop or a handler).

```
POST /api/v1/match/analyze   {"cv": <CV>, "job_text": "<the pasted posting>", "language": "tr"}
  -> {"job": <the posting as it was read>, "scoring": <score, gaps, breakdown>, "decision": <traffic light>,
      "optimization_allowed": true}

POST /api/v1/match/optimize  {"cv": <CV>, "job": <the "job" /analyze returned>, "company_name": "Acme", "language": "tr"}
  -> {"decision": <traffic light of the baseline>, "outcome": {"cv", "tailoring", "baseline", "uplift", "cover_letter"}}
```

`/analyze` reads the posting (S2-2) while it normalizes the skills of the CV (S2-3), matches them (S2-4), scores them and
decides the band (S2-5). `/optimize` runs the gate, then the tailoring loop with the hallucination validator (S3-1 to S3-3),
the re-scoring and uplift (S3-4) and the cover letter (S3-5).

| | |
|---|---|
| **The score is never taken from the client** | `/optimize` takes the CV and the *posting* (as `/analyze` returned it), not a score or a decision: the schema refuses any other field. It works the score out again with the same engine, the same normalizer and the same day as the pipeline, so whoever could send a score could not open the lock of the red band with a better one. The cost is one more scoring, which the shared embedding cache makes free (one batch of embeddings per request) |
| **The traffic light** | Red (below 65): `422 optimization_locked`, **before any model is asked to rewrite anything**. Yellow (65-79): open, with the warning (`decision.user_message`). Green: open. `optimization_allowed` is the field to use: `decision.optimization_unlocked` is true for green alone, because it means "highlighted" |
| **When the validator loop gives up** | The tailoring loop retries, then falls back. The answer is a **`200` with `outcome.tailoring.status = "fallback"`**: `outcome.cv` is the original CV exactly as it was sent, with a `warning` and a `fallback_reason`; `uplift` and `cover_letter` are `null`. `unchanged` (nothing to rewrite) is also a 200. A reply that is not usable is never half a CV |
| **Errors** | A failure of the AI service (unavailable, a timeout, a rate limit, any provider error, the embeddings too) is **one `503 llm_unavailable`** with a fixed message and `Retry-After: 30`: no provider text, no status of the provider, no trace. A rejected credential stays a `500 llm_configuration_error` (a fault of the installation) with a fixed message. A model that answers *unusably* is not an outage: reading the posting says `502 job_posting_extraction_failed`, and the tailoring and the letter fall back as above. A bad posting is a 422 with its own code (`job_posting_text_too_short`, `job_posting_not_a_job_posting`...) |
| **Deadline** | `MATCH_TIMEOUT_SECONDS` (default 120) covers the model calls: past it the answer is the same 503, and the usage log says `llm_timeout` |
| **Cost** | One usage log per call: `match_analyze` or `match_optimize`, with every token the model reported (the retries of the tailoring loop and the cover letter included), the model, the time, the result and, on failure, the error code. It is awaited and committed before the answer (a cost is never lost), through `UsageLogRepository`. Embedding tokens are **not** counted: the embedding provider's interface returns the vectors only. Migration `003` adds the two names to the list the database checks |
| **Nothing stored** | The CV, the posting, the optimized CV and the letter exist in the request and in the answer; nothing is written to the disk (checked with the audit guard of S5-4) and the database holds numbers and codes only (checked by reading its files). Each request builds its own services, so the memory of its skill normalizer and its embedding cache is gone with it |
| **Size** | `MAX_REQUEST_BODY_KB` (default 512) for every JSON or form body, kept **before** the application reads any of it: FastAPI reads a whole JSON body before it looks at the token (measured: 5 MB from a client with no token is read to the last byte), so a body that says it is too large is refused with a `413` without one byte read, and one that does not say, or lies, is cut off as it passes the limit. The CV upload has its own limit (`MAX_PDF_SIZE_MB`) |
| **Concurrency** | Where two steps do not need each other they run together with `asyncio.gather` (`gather_pair`: the posting is read while the CV's skills are normalized; if one fails the other is cancelled, so no model call goes on, and is paid for, for nothing). The rest of `/optimize` is a chain |

## Repository layer

All access to the tables goes through repositories (`app/db/repositories/`). A service asks a repository
for data; it never writes a query, and a route never even sees a repository.

```
route  --Depends-->  service  --calls-->  repository  --uses-->  session (one per request)
(HTTP only)          (the rules)           (data only)             (SQLAlchemy lives here)
```

```python
# a service (app/services/usage/service.py): rules, and calls on repositories
async def month_to_date(self, user_id):
    user = await self._users.get(user_id)                      # UserRepository
    start, end = month_bounds(self._clock())                   # the rule: the calendar month, UTC
    totals = await self._usage.sum_tokens(user_id, since=start, until=end)   # UsageLogRepository
    ...
# a route: asks for the service; the service is built from the repositories of the request
async def summary(user_id: UUID, service: Annotated[UsageService, Depends(get_usage_service)]): ...
```

**`BaseRepository[ModelType, KeyType, CreateSchemaType, UpdateSchemaType]`** gives every table
`get`, `get_multi` (paged, 500 at most), `count`, `create`, `update`, `delete` and `commit`/`rollback`.
There is a fourth type parameter, the type of the key, because accounts have a `UUID` and usage logs an `int`:
`UserRepository.get(1)` is a type error. Concrete repositories add the queries of their table:
`UserRepository` (`list_active`), `ApiKeyRepository` (`get_by_hash`, `list_for_user`),
`UsageLogRepository` (`list_for_user`, `sum_tokens`, `purge_old_logs`, `count_older_than`; **append-only**: `update` is refused).

| | |
|---|---|
| **Types** | `await users.get(id)` is `User \| None`, `create` wants a `UserCreate` and returns a `User`; `mypy` rejects the wrong key or schema (tested with `assert_type`, and by calling mypy from the test run) |
| **Schemas** | `UserCreate`, `UserUpdate`, `ApiKeyCreate`, `UsageLogCreate`... (`app/schemas/accounts.py`) are validated when they are built, not by the repository. An update changes only the fields that are set. The `Read` schemas are what a service hands back: plain data, never a database object, and never a key hash |
| **Unit of work** | a repository **flushes and never commits** (the caller owns the transaction): the request's session is committed when the request succeeds and rolled back when it fails. All repositories of one request share one session. `commit()` ends the unit of work early, with the same error handling (`UsageService.record` does, so a cost is never lost) |
| **Errors** | any database failure, whatever the driver raises, rolls the session back and becomes `DatabaseOperationError`: `DatabaseIntegrityError` (409: a duplicate, a missing parent, a check), `DatabaseUnavailableError` (503: connection lost, login refused, server down). The message is fixed text: no SQL, no value, no driver message (they repeat the values: `Key (key_hash)=(...) already exists`); the log has the error *type* only. A bug of the caller (`TypeError`...) is not hidden as a database error |
| **No business logic** | no scoring, no LLM, no clock, no quota in a repository: "the month", "tokens remaining", "over quota" are the service's. Enforced by the architecture tests (what a repository may import) |

**Enforced separation** (`tests/test_repository_architecture.py`): services and routes import no SQLAlchemy and
contain no SQL; routes do not import repositories or models; the services that handle a CV cannot import
`app.db` at all (zero data retention), only the usage service may see a repository.

**Notes.** The usual `async with session.execute(...)` is `await session.execute(...)` in SQLAlchemy 2.0
(`async with` belongs to streaming). A repository is not safe to share between concurrent tasks (one session,
one task). The PostgreSQL tests (`tests/test_repositories_postgres.py`) need `TEST_POSTGRES_URL` as in the
previous section.

## ATS round trip (the guard of every template or style change)

`tests/integration/test_ats_roundtrip.py` proves that the PDF the application makes can be read back with
nothing lost or scrambled:

```
Input JSON -> Jinja2 HTML -> WeasyPrint PDF (in memory) -> PdfPlumberExtractor (S1-1) -> text
           -> CV parser (S1-3) -> Output JSON, compared with the input
```

It runs in the normal `pytest` run, on 46 CVs: the mock CVs, the 15 golden CVs (each with English and Turkish
headings), a 14-position CV over five pages, and shapes that are hard to read (company names with commas, every
date shape, `C#`/`R&D`/ligatures, projects of every shape, a CV without a name, items too long for a line). It
checks, for each, that the extracted text keeps the reading order (headings, names, bullet points, skills),
that the extractor warns about nothing (no columns), and that the parsed CV **equals** the input: no skill, job
title, date, bullet point or contact detail lost, changed or invented. The whole round trip is in memory
(`bytes` and `io.BytesIO`); a test watches that no file is written.

**The stand-in.** The PDF, its text and the S1-3 parser are real. The language model inside the parser is
replaced by a *reference reader* (`tests/integration/ats_reader.py`) that sees **only the extracted text** and
rebuilds the CV from it, so a template that drops, hides, reorders or blurs a field cannot be read back and the
test fails. It does not prove what every ATS product can read: it proves that the text holds everything, in
order, in a form a careful reader can take apart. For the real model run
`pytest --live tests/live/test_ats_roundtrip_live.py -s` (needs `OPENAI_API_KEY` and the PDF engine).

**The test is tested.** Thirteen deliberate faults (a hidden bullet list, two columns, a reversed flex order
with the same DOM order, a contact line moved off the page, letter-spaced headings, floated text, skills left
out of the template, only the first bullet point...) are applied to a copy of the template, and the round trip
must fail on each; an unharmed copy must pass. Reverting any of the format rules above makes it fail too.

**In CI** set `REQUIRE_PDF_ENGINE=1`. Without the PDF engine the round trip is skipped on a developer machine,
which would turn the proof off silently; with the variable a missing engine fails the run.

**Limits of plain text** (the data of the round trip avoids them; a rule-based reader cannot resolve them
either): a company with no title, no dates and no bullet point directly followed by another heading; projects
that have no technologies, link or bullet point and only a description; a ` | ` inside a name; a word longer
than the page. Very sparse pages (a handful of lines) can make the extractor warn about a possible column
layout; a real CV is far longer. A contact item of more than 80 characters may wrap, and loses no character.

## PDF rendering (WeasyPrint)

`app.services.rendering.pdf` turns the Harvard HTML of a CV into a **PDF held in memory**:

```python
from app.services.rendering import build_pdf_renderer

renderer = build_pdf_renderer(settings)          # build once and share it
stream = await renderer.render_pdf(cv, language="tr")      # io.BytesIO at position 0

return StreamingResponse(stream, media_type="application/pdf",
                         headers={"Content-Disposition": 'attachment; filename="cv.pdf"'})
```

(There is no HTTP route for it yet; the example is how the API layer serves the stream.)

**What it guarantees** (each point is a test; the PDF tests run the real engine):

- **Zero disk persistence.** The PDF is made as bytes (`write_pdf()` without a target) and returned as an
  `io.BytesIO`. The module has no `open`, no path, no temporary file; a test watches every file write and
  every temporary-file request during real conversions and finds none. One honest detail: when WeasyPrint is
  imported for the first time it opens its own native libraries, which makes some empty temporary files; they
  hold no document and happen once per process, before any CV is converted.
- **Not on the event loop.** The work is CPU-bound, so it runs in a worker thread (`run_in_threadpool`), and
  at most `PDF_MAX_CONCURRENT_RENDERS` (default 2, at most 16) PDFs are made at the same time. Documents made
  at the same time do not mix (tested with four different people).
- **A text document, not a picture.** Vector text (selectable, copyable), fonts embedded, no images, and a
  **tagged PDF**: headings, paragraphs and list items of the HTML are kept as the PDF's logical structure
  (H1, H2, H3, P, LI), with the language and the title (the candidate's name) set.
- **Turkish letters** (ğ ş ı İ ö ü ç, upper and lower case) come out right, also in the headings: with
  `lang="tr"` `Eğitim` becomes `EĞİTİM`, not `EĞITIM`. The text layer is NFC (one character, not two).
- **Clean page breaks.** A4, an experience block is not split across pages, a bullet point is never cut, a
  heading is never the last line of a page, a very long word wraps inside the margin, and an entry longer
  than a page still loses nothing.
- **Closed to the outside.** The engine may not fetch anything: a document cannot make it read a local file
  or call a web address (tested against a local web server and a local image).
- **No document in logs or errors.** Logs hold sizes and durations; an engine failure becomes
  `The PDF could not be generated`, with the original error attached but not printed.

### Installing the PDF engine

WeasyPrint is a Python package plus the **Pango** libraries; `pip install` alone is not enough on Windows.
Without them the application still starts; the first PDF fails with a clear `pdf_engine_unavailable` error
(HTTP 503), and the real-PDF tests are **skipped**, not failed.

- **Windows.** Install [MSYS2](https://www.msys2.org) (default options). In the MSYS2 shell run
  `pacman -S mingw-w64-x86_64-pango`, close it, then in PowerShell
  `$env:WEASYPRINT_DLL_DIRECTORIES = "C:\msys64\mingw64\bin"` (for every new shell:
  `setx WEASYPRINT_DLL_DIRECTORIES "C:\msys64\mingw64\bin"`). WSL also works (install as on Linux).
- **Debian/Ubuntu (and Docker).** `apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0
  fonts-liberation`. `fonts-liberation` matters: a slim server image has no serif font, and Turkish
  letters need one with Latin Extended coverage.
- **Check it.** `python -m scripts.render_pdf --check` renders a Turkish test page and reports the pages, the
  fonts (embedded or not) and whether every Turkish letter is in the text layer. `--turkish`, `--long`
  (many pages: look at the page breaks) and `--input my_cv.json` write a PDF to `local_data/` for you to open.

### Limits

- The fonts are a web-safe serif stack (Garamond, Times New Roman, Times, Liberation Serif, Georgia, DejaVu
  Serif, serif); the first one installed on the machine is used and embedded. Where Garamond is missing the
  PDF is set in Times-like type, which is fine for an ATS and slightly different from a designer's Garamond.
- The PDF is as long as the CV; nothing is shrunk to fit one page.
- WeasyPrint warns that a future version will require the HarfBuzz-Subset library: install
  `libharfbuzz-subset0` (included above) to be ready.

## Harvard CV template (HTML)

`app/templates/harvard.html` and `app/templates/style.css` are the whole design of the CV document; they sit
alone in `app/templates/`. `HarvardHtmlRenderer` (Jinja2) turns a `CV` into **one self-contained HTML file**
(the style sheet is inlined): open it in a browser, print it to PDF, or hand it to the PDF engine of the next card.

```python
from app.services.rendering import build_harvard_renderer

html = build_harvard_renderer().render_html(cv, language="en")   # "en" or "tr": headings and months
```

Try it with a mock CV (long texts, three positions, four projects), or with your own CV as JSON:

```powershell
python -m scripts.render_cv                                   # writes local_data\harvard_sample.html
python -m scripts.render_cv --input my_cv.json --output cv.html --language tr
```

**What the template guarantees** (each point is a test, and the print rules are also checked with a real print
engine when WeasyPrint is installed):

- **One column, in the order of the CV.** No tables, grid, flex, floats, columns, positioning or `order`:
  the picture can never differ from the order of the text. Education comes first (Harvard order), then
  experience, projects, leadership and volunteering, skills, certifications, languages and, last, references
  (S7-4); a section without content is left out. References are printed exactly as the CV has them (name, then
  `title, organization`, then `email | phone`), never rewritten, and can be hidden with `include_references`.
- **The full CV is shown (S7-4).** A summary of several points is a real `<ul>` list (inline `•` marks in the text
  are split into points); a project shows its role and supervisor/organization, its dates and its technologies;
  a position shows its subtitle; skills are printed by group (`Languages: Python`), the technical skills no
  group holds come last under *Other* (*Diğer*), then the soft skills.
- **Semantic tags only.** One `<h1>` (the name; "Curriculum Vitae" if the CV has none), `<h2>` for sections,
  `<h3>` for every position, school or project, `<ul>`/`<li>` for bullet points, never nested. A PDF made from
  it has a logical text layer; the text of the PDF follows the document.
- **No graphics, no external files.** No images, icons, rating bars or photos; no web fonts and no CDN: the
  type is the web-safe stack Garamond, Times New Roman, Times, Georgia, serif.
- **A4 print rules.** `@page` is A4 with 16 mm / 15 mm margins; an experience block is not split across pages
  (`break-inside` and the legacy `page-break-inside`), a heading stays with what follows it, a bullet point is
  not split. On a screen the page is centred at A4 width.
- **A CV is untrusted text.** Everything is HTML-escaped (a bullet point of `<script>...` is shown as text);
  only `http(s)` and `mailto:` links are made, `javascript:` and `data:` stay plain text.
- **Nothing is changed.** The renderer adds, drops, translates or reorders no text: dates are written plainly
  (`Sep 2022 – Present`), the CV's own order of positions is kept.
- **Readable as plain text.** What a text reader (an ATS) finds in the PDF must tell the fields apart, so the
  format has rules (found by the ATS round trip, see below): **a pipe separates fields, a comma stays inside a
  field** (`Acme, Inc. | Istanbul, Türkiye`, `Name | Issuer | May 2021`); the technologies of a project carry a
  label (`Technologies: Python, pytest`); a list whose item has a comma in it uses semicolons; a date range is
  never collapsed and a lone start date ends with a dash (`Jun 2018 –`, `2020 – 2020`, a lone end is bare:
  `2016`); and a contact item of up to 80 characters is never broken over two lines.

**Limits.** The template does not shorten or fit a CV to one page: a long CV flows onto more pages. The headings
follow `language`, the content is the CV's own (no translation). WeasyPrint's output can differ from a browser's
print preview in small ways (fonts installed on the machine; Garamond falls back to Times New Roman).
Install the dependencies again after updating (`pip install -r requirements-dev.txt`): `Jinja2` is new.

## Cover letter

`app.services.cover_letter` writes a short, professional cover letter from the **optimized CV** and the job
posting, and lets nothing through that the candidate's CV does not support. It follows the same shape as the CV
tailoring loop: generate, check, retry with the exact reasons, or fall back.

```python
from app.services.cover_letter import build_cover_letter_service

writer = build_cover_letter_service(settings, llm)
result = await writer.write(optimized_cv, job_posting, scoring_of_optimized_cv,
                            original=original_cv, company_name="Acme Corp", language="en")
result.status                 # "generated" | "fallback" | "unavailable"
result.letter.content         # salutation, three paragraphs, closing, the candidate's name
result.letter.paragraphs      # exactly three
```

**Structure.** The model writes **three paragraphs and nothing else**: the output schema has one field per
paragraph (`hook`, `value_proposition`, `call_to_action`), so a fourth paragraph cannot even be expressed. The
salutation, the closing and the signature come from fixed templates (`Dear Acme Corp Hiring Team,` /
`Sincerely,` / the name in the CV), so the model has no place to invent a name or leave a placeholder. The
prompt (`app/services/cover_letter/prompts.py`, isolated and versioned) asks for 1) a hook that names the
position and the company, 2) a value proposition built on the strongest matched skills, tied to what the CV
shows, 3) a direct call to action. It forbids fabrication first, then drama, desperation and clichés ("Ever since
I was a child..."), exclamation marks and flattery of the company, and asks for 150-220 words.

**The company, the title, the skills.** The job posting does not carry the company name (the parser ignores
company marketing), so `company_name` is an **optional input from the user**. The company and the exact job
title must appear in the first paragraph, and the letter must name at least two of the **strongest matched
skills** (the posting's mandatory skills the CV has, then the preferred ones, from the re-scored CV). **Missing
information is a normal case**: no company, "N/A", "unknown" or a placeholder like `[Company Name]` all mean "no
company": the letter says "your organization" and the salutation is "Dear Hiring Manager,". A missing job title
gives "the open position". A placeholder in the model's answer (`[Insert Company Name]`, `<company>`, `XYZ`...)
is rejected and rewritten.

**The same hallucination validator.** Every paragraph of every attempt is checked by the S3-2
`HallucinationValidator` against the candidate's **original CV**: no tool, number, year, company or name that
the CV does not state. The company and the job title of the *posting* are masked first, because they are facts
about the job, not claims about the candidate (only those exact strings). The rule checks run next to it:
paragraph and total length, no salutation or sign-off in a paragraph, no placeholder, no cliché or buzzword (unless
the CV itself uses it), none of the skills the candidate lacks. A rejection is turned into feedback with the exact
words (`paragraph 2: you hallucinated the tool 'Kafka'...`) for the next attempt, at most `COVER_LETTER_MAX_RETRIES
+ 1` times (default 3 attempts, at most 6).

**Fallback.** If every attempt is rejected, the service never returns the rejected text: it returns a plain
template letter made only of facts (the given target, the posting's skills the candidate has, the latest position of
the CV), checked with the same validator (`status="fallback"` and a warning). If even that fails the result is
`unavailable` with no letter. Only infrastructure errors (provider down, bad credentials) raise.

**In the pipeline.** `OptimizationPipeline` writes the letter **only after a successful optimization** (after the
tailoring loop, the surfacing and the re-scoring), from the final CV and its re-scored result;
`pipeline.run(cv, job, company_name="Acme Corp")` returns it in `outcome.cover_letter`. After a fallback or an
unchanged CV there is no letter. `build_optimization_pipeline(..., cover_letters=False)` turns it off.

**Limits.** The checks verify that nothing is *invented*, not that the letter is persuasive or well written: read
the printed letters of `pytest --live tests/live/test_cover_letter_live.py -s`. The hallucination validator's name
heuristics (see its section) apply. The Turkish templates avoid grammatical suffixes on the company name
("{company} bünyesindeki ...") because a name cannot be inflected safely.

## Re-scoring and uplift

`app.services.uplift` closes the loop: it **scores the original CV, tailors it, and re-scores the result with the
very same engine** (the S2-5 formula on the S2-4 matches: same weights, same reference date), so the improvement
can be shown in points before the candidate applies. There is no scoring logic in this package; it only calls the
engine twice and subtracts.

```python
from app.services.uplift import build_optimization_pipeline

pipeline = build_optimization_pipeline(settings, llm)          # build ONCE: the scoring engine owns the cache
outcome = await pipeline.run(cv, job_posting, company_name="Acme Corp", language="tr")
outcome.cv                       # the CV to use: tailored (+ surfaced skills), or the original untouched
outcome.uplift.original_score    # 70
outcome.uplift.optimized_score   # 85 (after the stuffing penalty)
outcome.uplift.delta             # +15: a difference in POINTS, never a relative percentage (50 -> 60 is +10)
outcome.uplift.message           # "Uyum skorunuz %70 -> %85: +15 puan. ..."
outcome.cover_letter             # the cover letter for the optimized CV (see "Cover letter")
```

The re-scoring runs right after a **successful** tailoring loop. After a fallback or an unchanged CV nothing
changed, so nothing is measured (`uplift` is `None`). Whether a candidate may be optimized at all (the traffic
light) is decided by the caller from `outcome.baseline`.

**Keyword stuffing.** A lightweight frequency and density check on the sentences and the skill lists of the
tailored CV, for the keywords of the posting under all their names (`k8s` counts for `Kubernetes`). A keyword is
stuffed if it is named more than **2 times in one position** (the summary has its own allowance; a skill listed
twice counts), or if it takes more than **4%** of all the words (with at least 4 mentions, more than the original
had). Each stuffed keyword costs **5 points** off the optimized score, at most 25. Repetition that the original
CV already had is never penalized: the allowed number is the limit or the original's own count, whichever is
higher. The penalty is subtracted after the engine has scored the CV, so it can only ever lower the number.
Limits: `STUFFING_MAX_MENTIONS_PER_POSITION`, `STUFFING_MAX_DENSITY`, `STUFFING_PENALTY_POINTS`,
`STUFFING_MAX_PENALTY`.

**Important: why surfacing exists.** The scoring engine reads the skill lists, languages and project technologies
of a CV, **not its sentences**, and the tailoring loop only rewrites sentences and must not add skills the candidate
lacks. So a tailored CV scored by the same engine would score exactly as before: the uplift would always be 0
(measured on the 15 golden CVs: +0 in all of them). What really changes a CV's match is the ordinary ATS step the
pipeline does after a successful loop: a job requirement that the candidate demonstrably wrote about in an
experience bullet, but never listed as a skill, is added to the skills list, in the employer's wording
(`uplift.surfaced_skills` says which). Nothing is invented: the requirement is named in the candidate's own text
(under any of its known names), only skills the dictionary knows are surfaced, and the hallucination validator
checks the result. Turn it off with `SURFACE_EVIDENCED_SKILLS=false` (then the uplift is 0 by construction). The golden
CVs list every skill they mention, so they show no gain; a CV that names `pytest` in a bullet but not in its skill
list, for a posting that requires it, goes from 70 to 100 (+30) in the tests.

**Limits.** The uplift measures what the *engine* sees; a tailored CV can read much better to a human or an ATS
without moving it. Skills the dictionary does not know are not surfaced. The baseline is scored a second time
inside the uplift (deterministic, embeddings cached) so that both numbers come from one engine by construction.

## Tailoring loop (generate, validate, reject and retry, fall back)

`TailoringService` (`app/services/optimization/tailoring.py`) is the entry point for optimizing a CV. It
wires the generator (S3-1) to the validators (S3-2) and owns the retry loop, built with `tenacity`
(`AsyncRetrying`; there is no hand-made loop):

```python
from app.services.optimization import build_cv_tailor

tailor = build_cv_tailor(settings, llm)
result = await tailor.tailor(cv, job_posting, scoring_result, language="tr")     # -> TailoringResult
result.status    # "optimized" | "unchanged" | "fallback"
result.cv        # ALWAYS safe to show: the tailored CV, or the original CV untouched
result.warning   # for a fallback: a message for the user (Turkish by default, or "en")
```

One attempt: the generator asks the model (with the feedback of the last rejection); the answer goes
**straight to the validators**, before anything is merged or returned: the `HallucinationValidator` (nothing
may be stated that the original CV does not state) and the rule checks of the prompt. A rejection
(`HallucinationError`, `RuleViolationError`, or an answer that does not match the schema) is intercepted, and
its exact reasons become the feedback of the next attempt through tenacity's `before_sleep` hook, for example
`work_experience[0].bullet_points[2]: you hallucinated the tool 'AWS', which is not in the original CV. Remove
it, or use only wording the original CV already contains.` Only the latest rejection is sent. A clean answer
ends the loop at once; it is merged into the original CV (company, title, dates, skills, education and contact
always come from the original), passes the **preservation check** (below) and is validated a last time.

| Rule | What happens |
|---|---|
| Attempts | at most `OPTIMIZE_MAX_RETRIES + 1`, never more: `stop_after_attempt`, no waiting. Default 2, so **3 attempts**; the setting cannot exceed 5 |
| Every attempt rejected | the loop does **not** crash and does **not** return the rejected data: `status="fallback"`, `cv` is the original CV exactly as given, `optimized` is `None`, `warning` says so, `fallback_reason` is `hallucination`, `rule_violation` or `invalid_output` |
| One sentence is rejected by the validator or the rule checks (S8-3) | no whole-CV fallback: **only that sentence** (the summary, one bullet point or one position) goes back to its original text, the rest of the rewrite is kept, and the result is checked again. `fallback_where` says which ones. See "Per sentence" below |
| The tailored CV lost a number, a date or a section (S7-2) | no retry and no whole-CV fallback: **that item** goes back to its original text and `result.fallback_items` counts it. See "Preservation check" below |
| The CV has nothing to rewrite (no bullets, no summary) | no model is called: `status="unchanged"` |
| Infrastructure errors (provider down, bad credentials) | they raise (`LLMUnavailableError`, `LLMConfigurationError`) and are not hidden behind a fallback: they are not the model's fault |

The card calls the limit `MAX_RETRIES`; in this project it is the environment variable
`OPTIMIZE_MAX_RETRIES` (`LLM_MAX_RETRIES` is something else: retries of a failed network call). Deciding whether a
candidate *may* be optimized (the traffic-light status) is the caller's job. No CV content and nothing the model
wrote is logged; log lines hold counts and reasons.

### Preservation check (S7-2): tailoring changes wording, never what the CV states

The validators stop a model that *adds* something. `preservation_check(original_cv, optimized_cv)`
(`app/services/optimization/preservation.py`) stops the opposite: a clean answer that quietly *loses* the "30 %"
of a bullet, the year a position started or a whole section. It is a pure function (no model, nothing logged,
neither CV changed) and returns a list of `MissingItem(kind, where, value)`; an empty list means nothing was lost.

| Kind | What must survive |
|---|---|
| `number` | every number written in the original text (percentages, counts, amounts, years in a sentence; `2,5` is `2.5`) is still written in the same entry: a bullet may be reworded, merged or reordered inside its position, a number may not leave it. The same for the summary, education (GPA), projects, leadership and references |
| `date` | every start, end and certification date of every entry is still the same date (case and surrounding spaces ignored) |
| `section` | no entry of a list section (experience, education, projects, certifications, languages, leadership and volunteering, references) is gone; the summary, the skill lists and the contact details are still there |
| `skill` | a skill that the **original summary** names (from the technical skills of the CV) is still named by the tailored summary |

**Per item, not all or nothing.** `restore_missing` puts the original text back wherever the check failed: the
summary, one position, one section, each counted once however much it lost. What passed keeps its tailored
wording, and an answer that loses a number in one position costs only that position its rewrite. No retry is
spent (the model would only be asked again for the same trade-off). The number of items that fell back is
`TailoringResult.fallback_items` (a count, never CV text; it is part of `outcome.tailoring` of
`/api/v1/match/optimize`; `0` when nothing was lost). `TailoringResult.optimized` is rewritten to match, so it never
claims wording that was thrown away.

**Per sentence (S8-3).** When every attempt is rejected, the old behavior was the original CV for everything.
`app/services/optimization/salvage.py` now reads *where* the last rejection found its problems and puts the
original text back at exactly those places: `summary`, one bullet point (`work_experience[1].bullet_points[0]`)
or one position (`work_experience[1]`). A reverted bullet is replaced, in its place, by the original bullet(s)
it rephrased. The whole result goes through the validator and the rule checks again (up to three rounds) before
it is returned, so a sentence is never kept on trust. Two cases still return the whole original CV: a problem
that belongs to no sentence (a skill list, a contact detail, a changed company) and a rewrite that would be
reverted completely. The places are `TailoringResult.fallback_where` (a tuple of place names, never text; its
length equals `fallback_items` when it is given) and part of `outcome.tailoring`. Logs say only
`cv_tailoring_salvaged attempts=N reverted=N`.

**Keyword repetition is refused in the loop (S8-3b).** The score subtracts a penalty when a job keyword is named
more than twice in one position or in the summary (`stuffing_max_mentions_per_position`, see "Re-scoring and
uplift"). The rule checks (`check_output`) now apply the **same limit** while the model is writing: a position or
summary that names a keyword too often is rejected with "names the keyword 'X' N times; use it at most M times",
the model is told, and what stays too repetitive goes back to the original text (`fallback_where` says where). So
the score no longer loses points *after* a rewrite the loop had accepted. A repetition the original CV already had
is allowed (a CV is never punished for its own history). The uplift log line ends with `where=place:count>allowed`
(places and counts only, never the keyword) so a penalty can be traced to a part of the CV.

Not changed by this card: the hallucination validator (a skill the CV lacks is still rejected), the score uplift
calculation (it measures the CV that is returned). The sections the model cannot rewrite (references, leadership
and volunteering, project role, supervisor and dates, education, certifications, languages, contact, skills) are
carried over from the parsed CV verbatim by the merge. **References are third-party data**: they are never sent to
the model (`cv_context` is an allowlist: no references, no leadership entries, and no project supervisor) and
never logged. A number inside a different notation (`1,000` written as `1000`) counts as lost: the check errs
towards keeping the original.

### Confirmed skills (S7-6) and languages (S8-3): listed, never written about

`SkillSet.user_attested` holds the skills a person added and confirmed themselves (a subset of
`technical_skills`: a skill taken out of the list is no longer confirmed; each is confirmed once). **Only the
person sets it**: the model that reads a CV cannot (`CVExtraction` drops whatever it writes there), and the
tailoring model never sees these skills in the CV it is given. What the backend enforces:

| Rule | Where |
|------|-------|
| A confirmed skill may be in the skills list of the optimized CV and the PDF, like any original skill | `HallucinationValidator._skills` (the skill set includes them) |
| The summary, the bullet points, the project descriptions and `keywords_used` may **not** mention one, in any of its names, unless the CV's own words (outside the skill lists) already do | validator: the words, numbers and tools of the original are read from `without_attested(cv)`; `_sentences` and the keywords use `shown` skills only |
| The rule checks forbid them too, and the model is told so (`"importance": "listed_only"`, prompt `cv_optimization_v2`) | `forbidden_terms` (kind `attested`), `check_output`, `gap_context` |
| An optimized CV may not confirm a skill the original did not | validator `_attested` |
| A skill that was not confirmed and is not in the original never appears (as before) | validator `_skills` |
| A cover letter does not build on a confirmed skill (not a "strongest skill", and forbidden in the text) | `build_brief` |
| Only counts are logged; skill names and CV text are not | (as everywhere) |

**Confirmed languages (S8-3)** work the same way. `SkillSet.user_attested_languages` holds the names of the
languages the person confirmed (a subset of `languages`; each once; the extraction model cannot set it). The
language is in the Languages section with the level the person chose, in the CV's own format (`Almanca (Orta-üstü
(B2))` for a Turkish CV with word and code, `German (B2)` for a CV that writes bare codes). No summary line, bullet
point or project text may mention it in any of its names (forbidden term kind `attested`, the same validator
rule), the model is not shown it (`without_attested`), and an optimized CV may not confirm a language the original
did not. **Experience and Projects are never changed because of a confirmed item**: nothing is written about it.

The score counts a confirmed skill like a listed one (the open decision of the card, answered "yes"): the
analysis is simply run on the CV with the skill in it, and the page says how many skills are confirmed.
Note that a person can therefore raise their own score by confirming skills: that is their CV and their
word, which is why the confirmation is explicit, labelled everywhere and never used to write a sentence.

## Hallucination validator

`app.services.hallucination` is the barrier between the model's answer and the user: **nothing may be in
the optimized CV that the original CV does not state.** It compares the core entities of two CVs with plain
set and string logic (no model, no cost, the same answer every time) and raises a `HallucinationError`
that lists every fabricated item with its exact words. It never fails silently: it returns only when it
found nothing.

```python
from app.services.hallucination import build_hallucination_validator

validator = build_hallucination_validator()          # dictionary-only SkillNormalizer: deterministic
await validator.validate(original_cv, optimized_cv)              # two CVs
await validator.validate_optimized(original_cv, optimized)       # the model's OptimizedCV
# HallucinationError: "The optimized CV contains information that is not in the original CV:
#   tool 'Kafka' (work_experience[0].bullet_points[1]); company 'Initrode Inc' (work_experience[2].company)."
error.fabricated   # (FabricatedItem(kind, value, where, expected), ...)
error.feedback()   # one instruction per item for the retry message to the model
```

| Entity | Rule |
|---|---|
| Companies, job titles, locations, dates of each position | every position must be an original one (same company and title) with the same dates; an extra or twice-listed position is fabricated |
| Contact, education, certifications, languages, projects | every entry and every value is the original's |
| Skills (technical, soft, project technologies, languages) | after S2-3 normalization, `optimized - original` must be the empty set (`Kubernetes` is `k8s`, `JS` is `JavaScript`; `Java` is not `JavaScript`) |
| Sentences (summary, bullets, descriptions) | no technology the original does not have, no name-like word it never uses, no number and no year it does not contain |

A fact is "in the original" if the candidate wrote it anywhere (a skill list or a sentence), under any of
its known names. Rephrasing passes: other verbs, reordered or dropped bullets, `k8s` as `Kubernetes`,
"managed a team" as "team leadership". Omissions are never hallucinations.

**How tools are found in sentences.** Exactly: every technology of the synonym dictionary (any name,
two-word names too). Everyday words that are also tools (`Go`, `Excel`, `Spark`, `Rest`...) count only when
written like a name (capitalized, not at the start of a sentence). Best effort: a word that *looks like a name*
(`FastAPI`, `S3`, `C++`, a capitalized word inside a sentence) that the original never uses. The general
skills of the dictionary (`leadership`, `communication`) are not looked for in sentences: that would flag
ordinary rephrasing. `ignored_terms=[...]` whitelists a domain acronym.

The words of a skill the dictionary knows are never "unknown names": `Machine Learning` is one known skill, also in a
Turkish CV that says `Makine Öğrenmesi`.

**Known limits.** (1) A plain name nobody knows, written at the *start* of a sentence, is not caught (every
sentence starts with a capital); mid-sentence it is. (2) A skill the dictionary does not know, written in
another language than the original, looks like a new skill: pass a normalizer with model fallback if you
prefer recall over determinism. (3) The validator checks that facts are *new*, not that a sentence is *true*.
(4) A new soft-skill label added to a *skill list* is a new skill, even if a sentence says "managed a team".

The tailoring loop (below) runs the validator on every answer and sends the exact words back to the model
on a retry; it cannot be switched off.

## CV optimization (prompt and output schema)

`app.services.optimization` asks the language model to rewrite the **experience bullet points** (and the
summary, if the CV has one) for one job posting: the posting's terminology where the candidate really has
the skill, strong action verbs, STAR style, a professional tone, and **nothing invented**.

```python
from app.services.optimization import build_cv_generator

generator = build_cv_generator(llm)                 # ONE attempt, nothing checked
optimized = await generator.generate(cv, job_posting, scoring_result, feedback=())   # -> OptimizedCV
```

This is only the generation step. What makes it safe to use is the loop around it (see "Tailoring loop").

The inputs are the parsed CV (`CV`), the posting (`JobPosting`) and the gap analysis of the scoring step
(`ScoringResult`). Whether a CV *may* be optimized (the traffic-light status) is decided by the caller: this
module does not look at it.

**The output schema (`OptimizedCV`)** is deliberately smaller than the CV: a summary and, per position,
`source_index`, `company`, `job_title` and `bullet_points`. Each rewritten bullet has `text`,
`source_bullets` (which original bullets it rephrases) and `keywords_used` (which posting keywords it
contains). There is **no field for dates, contact details or skills**, so the model cannot change them, and
the rest of the CV always comes from the original. The schema follows the OpenAI strict-mode rules (a test
checks the schema the SDK really sends).

**The prompt** is the constant `OPTIMIZATION_SYSTEM_PROMPT` in `app/services/optimization/prompts.py`
(version `PROMPT_VERSION`; the module docstring explains each design choice). It is built in this order:

1. *Absolute rules against fabrication*, which override everything else: "Do NOT invent metrics, dates,
   companies, roles, or skills. Rephrase existing truths only, using the terminology of the job
   description." Numbers are copied verbatim, verbs keep their scope ("assisted" never becomes "led"), and
   the requirements the candidate lacks are named (with their abbreviations and translations) and forbidden,
   also as hints ("familiar with", "exposure to").
2. *STAR*, only as far as the original supports it: context and result appear only if the original states
   them; a bullet that only states an action stays an action.
3. *Keywords*: mirror the posting's wording for skills the candidate has; no stuffing.
4. *Tone*: objective, no self-praise, a list of banned buzzwords, no exclamation marks, at most 300 characters.
5. *Structure* and *security*: every position once, in order; nothing dropped; the CV and the posting are
   data between markers (look-alike markers inside them are neutralized), never instructions.

The model is never sent the contact details or the project links. To change the prompt, change the constant,
bump `PROMPT_VERSION` and run `pytest --live tests/live/test_optimization_live.py -s`.

**The prompt is not the only line of defence.** After each answer, plain string and set logic
(`guards.py` and the independent hallucination validator above, no model) checks it against the original CV, and a failing answer is sent back to the model
with the reasons (`OPTIMIZE_MAX_RETRIES`, default 2); if it never gets clean, the original CV comes back:

| Check | Rejects |
|---|---|
| Lacking requirements | any missing critical skill or improvable point, under any of its names (the dictionary's aliases too); `Java` is not found in `JavaScript` |
| Numbers | a number (metric, amount, year) that the original position does not contain |
| Structure | a changed company or title, a missing or reordered position, an invented, dropped or surplus bullet, a summary when the CV has none |
| Keywords | `keywords_used` entries that are not in the bullet's text or not job keywords |
| Tone | a banned buzzword (unless the candidate's own CV uses it), an exclamation mark, a bullet over 300 characters |

A requirement that the candidate's own text already contains is not "lacking", so a bullet that really
says "Kubernetes" is never rewritten away. **What the checks cannot do** is judge whether a sentence is
*true*: a model that regroups facts into a misleading claim, or names a new person or place, is not caught
by string logic. Read the before/after pairs the live test prints.

## Traffic-light decision engine

`app.services.decision` turns the score of the scoring step into a traffic-light **state, a color and a
message**. It is pure Python (no I/O, no model, no async; importing it loads neither numpy nor the OpenAI
SDK, and a test checks that) and it only *describes* what may happen next: it never starts the CV
optimization and never touches a screen. Whoever receives the result (the API, the UI) acts on it.

```python
from app.services.decision import build_decision_engine

engine = build_decision_engine(settings)
decision = engine.decide(scoring_result, language="tr")     # -> DecisionResult
decision.status                  # MatchStatus.WARNING_ACTIVE   (serializes as "WARNING_ACTIVE")
decision.color_code              # "YELLOW"
decision.user_message            # "Başvurabilirsiniz, ancak dikkatli olun: uyum skorunuz %74. ..."
decision.optimization_unlocked   # False (True only for APPROVED: a flag for the caller, it starts nothing)
```

| Score | `status` | `color_code` | Message |
|---|---|---|---|
| 0 - 64 (`< LOCKED_THRESHOLD`) | `LOCKED` | `RED` | Firm: advises against applying; names the missing critical skills (or the experience shortfall) |
| 65 - 79 | `WARNING_ACTIVE` | `YELLOW` | Cautionary: lists **every** missing critical skill by name |
| 80 - 100 (`>= APPROVED_THRESHOLD`) | `APPROVED` | `GREEN` | Motivational: the CV optimization is unlocked; may suggest the preferred skills to feature |

Every score falls into exactly one tier (65 + 15 + 21 scores, no gap, no overlap): the boundaries 0, 64, 65,
79, 80 and 100 and all the scores between are tested.

**Thresholds** are the constants `LOCKED_THRESHOLD = 65` and `APPROVED_THRESHOLD = 80` in `app/core/config.py`;
the same-named settings (`LOCKED_THRESHOLD`, `APPROVED_THRESHOLD` in `.env`) default to them, and
`DecisionEngine(locked_threshold=..., approved_threshold=...)` takes them as arguments. Nothing else in the
decision code contains 65 or 80 (a test scans for it). Thresholds that would leave a band empty or make two
bands overlap (`1 <= locked < approved <= 100` must hold) are rejected at startup. The scoring ceiling (a
missing critical skill never reaches green) is derived from `APPROVED_THRESHOLD - 1`, so it follows the
threshold wherever you set it.

**Defensive input.** A score must be a whole number: `None`, strings, floats (even `65.0`), `NaN` and `bool`
are rejected with `InvalidScoreError` (`decision_invalid_score`, 422). A whole number outside 0 to 100 is
clamped to the nearest end (and logged) before the tiers apply. `decide` accepts only a `ScoringResult`.

**Messages** are templates in Turkish (default) or English, filled only with what the `ScoringResult` says
(the score, the exact missing critical skills, the improvable points, a checked experience shortfall):
nothing is invented. Skill names are never logged.

**Honesty notes** (card S9-2). Two sentences are added to the message of any tier when they apply:

* **Borderline.** A score within `borderline_margin` points (2) of a boundary is tentative: the score comes
  from a model's reading of two texts, and a second reading can move it a few points. `decision.borderline`
  is `"up"` (a few points would reach the band above), `"down"` (a few points would drop to the band below)
  or `null`, and the message says so ("treat this result as approximate"). It is never `"up"` while a
  missing critical skill holds the score under green: only that skill can lift it, not a few points.
  `DecisionEngine(borderline_margin=0)` turns it off.
* **Experience that could not be checked.** When the posting asks for a minimum of years and the CV dates
  do not prove any, the score leaves experience out; the message now says so (and how to fix it: add dates)
  instead of staying silent. It never blames the person.

A green score with an experience shortfall now names it too (before, only yellow and red did).

## Scoring

`app.services.scoring` turns the semantic matches of S2-4 into a **deterministic, explainable score**:
a whole number from 0 to 100, the missing critical skills, the improvable points and a short rationale.
The score itself is plain arithmetic (`formula.py` has no I/O and no randomness; a test checks that), and
the rationale is a template filled with the same numbers, so it cannot disagree with the score. A model
only ever helps one step *before* the arithmetic: the verified requirement judge (see "Match quality"
below), which can turn an open requirement into a match, never change a number.

```python
from app.services.scoring import build_scoring_service

scoring = build_scoring_service(settings)        # build ONCE and share it (it owns the embedding cache)
result = await scoring.score(normalized_job, normalized_cv, language="tr")   # -> ScoringResult
result.score                    # 74
result.missing_critical_skills  # ["Kubernetes"]            (mandatory skills the CV lacks)
result.improvable_points        # ["Redis"]                 (preferred skills the CV lacks)
result.rationale                # "Skor %74: 4/5 zorunlu beceri karşılanıyor; eksik kritik beceri: ..."
result.breakdown                # every number the score was made of
```

**The formula**, in this order (`ScoringConfig` holds the numbers):

| Step | Rule | Default |
|---|---|---|
| Coverage | share of mandatory skills met x 80 + share of preferred skills met x 20 (a posting with only one kind: that share alone). A near miss counts part of a requirement (see "Match quality") | 80 / 20 |
| Critical penalty | minus 10 points for every missing mandatory skill, on top of its share (a near miss costs only the part it did not earn), **at most 30 in all** (S8-1, see "Stable matching") | 10, limit 30 |
| Experience | times `0.45 + 0.55 x min(1, years found / years required)`; no multiplier if the posting states no years or the CV's years cannot be read | floor 0.45 |
| Ceiling | while a mandatory skill is missing the score cannot exceed 79 (`APPROVED_THRESHOLD - 1`): a missing critical skill is never a "great match", however long the list was | 79 |
| Cap | if **no** mandatory skill is met (near misses do not count as met) the score cannot exceed 20, whatever the preferred skills | 20 |
| Rounding | half up, to a whole number 0-100 | |

A requirement counts as met exactly when S2-4 says `matched` (by name, by embeddings, or by the verified
judge). A near miss (similar, but under the threshold) is not met; it appears in `breakdown.gaps` with the
closest CV item, so a person can look.
`missing_critical_skills` and `improvable_points` use the employer's wording (`K8s`, not `kubernetes`).
The CV offers as evidence its technical and soft skills **and its languages and project technologies**
(`NormalizedCV.all_skills()`), so "İngilizce" in a language list meets an "English" requirement.

Years of experience come from the CV's job dates: time that two jobs share counts once, `Present` means
the date given to `score(as_of=...)`, a job without a readable start and end is skipped (never assumed),
and a CV whose jobs are all unreadable is reported as "could not be checked" instead of being treated as
zero years. The rationale is Turkish (`language="tr"`, the default) or English (`"en"`); the score is the
same in both. A posting with no mandatory and no preferred skills cannot be scored
(`NoScorableRequirementsError`, `scoring_no_requirements`, 422). Soft skills are not part of the score.

**Evaluated against the golden set (S2-1).** The whole chain (normalization, matching, scoring) runs on
the 15 golden pairs from the golden set command line:

```bash
python -m tests.golden_set --matcher tests.golden_set.scoring_adapter:offline_matcher   # formula, no network
python -m tests.golden_set --matcher tests.golden_set.scoring_adapter:live_matcher      # real models
```

The offline run (perfect parsing, a toy embedding model) passes all 15 cases: score range, traffic-light
status and missing skills. The live run also measures the language and embedding models. Four of the
golden ranges had to change when the formula was evaluated; the table and the reasons are in
[`tests/golden_set/README.md`](tests/golden_set/README.md).

**Limits.** The score is only as good as its inputs: the job posting parser (what counts as mandatory),
the skill normalization and the matching threshold (see "Semantic matching": calibrate it). The weights
and penalties are a judgment, calibrated on 15 synthetic cases; change them in `ScoringConfig` together
with the golden ranges.

### Match quality: the requirement judge and partial credit (S6-3)

Embeddings compare skill **names**. They catch a synonym ("veri ön işleme" = "data preprocessing") but not
a *specific case of a broader requirement*: a CV that lists "CNN" does not look like "image-based AI
systems" to an embedding model, so a good candidate scored 0. Two changes fix that without giving up the
rule that a model never decides a score.

**1. The requirement judge** (`app/services/judge/`). After the embeddings, the requirements still
`missing` go, in **one** batched call with the skills of the CV, to the model. For each requirement it may
name the id of **one CV skill** that meets it; it can only point at a skill that is in the list.

| Where | What it does |
|---|---|
| Code, before | A requirement that is a **technology** of the synonym dictionary (Python, Docker, ...) is never sent: only the same technology meets it. Over `MATCH_JUDGE_MAX_REQUIREMENTS` requirements or `MATCH_JUDGE_MAX_SKILLS` skills are cut |
| Prompt | Only the specific meets the general (never the reverse); "related" is not enough; when in doubt leave it out |
| Code, after | An id outside the lists, a requirement answered twice or an unknown requirement is dropped. A model failure or a malformed answer leaves the requirement open and raises nothing |
| Memory | A match is remembered for the request while its CV skill is still there, so re-scoring the optimized CV can never lose a match the original CV had |

A judged match is `method="judge"` (the embedding similarity is kept), counts as met, and is reported in
`breakdown.judge_matched` and in the rationale ("1 requirement was matched because a more specific skill in
the CV meets it"). Only skill **names** are sent (the same as for embeddings); names are never logged.
Switch it off with `MATCH_JUDGE_ENABLED=false` (embeddings only).

**2. Partial credit.** A requirement whose best CV skill is similar but under the threshold used to count 0.
Now it earns part of a requirement: 0 at `PARTIAL_CREDIT_FLOOR` (0.65), growing linearly to
`PARTIAL_CREDIT_MAX` (0.5) just under `SEMANTIC_MATCH_THRESHOLD`. For example, with the defaults a
similarity of 0.80 earns 0.375. It is still *missing*: it stays in the gap list, in `missing_critical_skills`,
under the ceiling, and it never lifts the cap. It only means a near miss no longer weighs like a total
absence, which matters most for a posting with few mandatory skills. `breakdown.partial_credit` shows the
total. Set `PARTIAL_CREDIT_MAX=0` to switch it off. If the threshold is not above the floor, partial credit
is off.

The reported case (a CV with "CNN", a posting asking for "CNN" and "Görüntü tabanlı yapay zeka sistemleri")
is a regression test: the score goes from 40 (only "CNN" met, one critical skill missing) to 100.

**Limits.** The judge is a model, so it can be wrong; the code can prove the answer points at a real CV
skill, not that the skill truly meets the requirement. That is why the prompt is strict, why technologies
are excluded, and why every judged match is visible in the breakdown. Changing the prompt means bumping
`PROMPT_VERSION` in `app/services/judge/prompts.py` and re-reading a few real postings.

### Stable matching (S8-1)

One CV and one posting gave **40, 0, 27, 98 and 79** on five runs of the page, with no change in
between. The formula is plain arithmetic, so the difference came from before it: the model read the
posting a little differently each time (12 mandatory requirements, then 13, a skill moved from
"mandatory" to "preferred") and judged the open requirements a little differently each time (1 of 12
met in one run, 5 of 13 in the next). Temperature was already 0 (`LLM_TEMPERATURE`, the default, sent
with every structured request: a test checks it); a model at temperature 0 still does not answer the
same way twice. Four changes, each with its tests:

1. **A posting text is read once.** `app/services/job_posting/cache.py` remembers the reading of a
   text (the key is a SHA-256 of the text with its spaces collapsed and the prompt version), so the
   same posting gives the same list of requirements on every run. It is in the memory of the process
   only (nothing on a disk), at most `JOB_POSTING_CACHE_ENTRIES` readings, each forgotten after
   `JOB_POSTING_CACHE_TTL_SECONDS`, and a restart empties it. It holds **what a posting states, never a
   CV and never the text**: everything that comes from a CV (the normalized skills, the embeddings,
   what the judge decided) is still made again for every request and forgotten after it, as the
   zero-retention rule says. Cost: a person who pastes the same posting again does not pay for a second
   reading.
2. **A reading that looks wrong is an error, not a score.** `plausibility.py` checks, in code, three
   signs: a "skill" of more than 8 words (a sentence copied from the text), one or two requirements
   from a posting of 2,500 readable characters or more, and far fewer requirements (less than half, of
   6 or more) than the last reading of the same text (a small record of one number per text outlives
   the reading itself). The model is asked again with the reason (counts and places, never the text);
   if the last attempt is still doubtful the answer is `job_posting_extraction_failed` (502) and no
   score is made. A posting with no requirement at all is still told as such, not asked again.
3. **The critical penalty has a limit.** Before, every missing mandatory skill cost 10 points with no
   end: a CV that met 6 of 12 mandatory skills had a coverage of 52, lost 60 to the penalty, and scored
   0. Now the penalty stops at 30 (`ScoringConfig.critical_penalty_max`): three missing skills cost 10
   points each, the rest only take their share of the coverage. A single answer of the model (one
   requirement judged met or missing) now moves a score by at most its share (80 divided by the number
   of mandatory skills) plus 10, and a score is 0 only when the coverage itself is 30 or less. Nothing
   else changed: the ceiling of 79 while a mandatory skill is missing, the cap of 20 when none is met,
   and the traffic-light thresholds (red below 65, green from 80) are as they were.

   | Manual run (mandatory met, preferred met) | Score then | Score now |
   |---|---|---|
   | 8 of 11, 7 of 12 | 40 | 40 |
   | 6 of 12, 7 of 12 | **0** | 22 |
   | 8 of 12, 8 of 12 | 27 | 37 |
   | 13 of 13, 11 of 12 | 98 | 98 |
   | 11 of 12, 12 of 12 | 79 | 79 |

   None of the five changes its colour: 40, 22 and 37 are red (below 65), 79 is yellow, 98 is green.
   The spread between runs shrinks, but the judge is still a model: the table shows what the formula
   does with the numbers of the runs, not that the runs agree. What the real model does is measured by
   `tests/live/test_match_stability_live.py` (below); reshaping the judge is the next card (S8-2).
4. **A rejected optimization is logged by kind.** `hallucination_detected items=3 kinds=skill=2,number=1`
   and `cv_tailoring_rejected ... kinds=...` say what *kind* of thing the model added (skill, tool,
   number, date, company ...) and how many, never the words. Before, the log only said `items=1`, and
   a CV that kept falling back to the original could not be explained.

**The failure set** (`tests/match_failures.py`) holds the manual runs and the near matches (a CV skill
"CLTV Modelleme" against the requirement "CLTV modellerinde gelişim", reported as scoring about 0%)
as synthetic data: no real person, CV or posting. A case is added when a manual run finds a new one.
`tests/test_scoring_penalty_curve.py` replays the five runs through the formula (the old one, to
show it gave the numbers of the page, and the new one) and checks the curve over every small posting;
`tests/test_match_failure_set.py` makes the fake model read the posting differently on each call and
asserts that the application gives the same score on every run (and, with the memory switched off,
that it did not).

**Measuring the real model (outside the default run).** After putting your key in `.env`:

```bash
pytest --live tests/live/test_match_stability_live.py -s
```

It analyzes a synthetic CV and posting five times without the memory (the spread it prints is the
model's own) and five times with it (the spread must be 5 points or less), and runs the near-match
cases (expected to fail until S8-2: they are marked `xfail`). It costs a few cents. If the first spread
is large, the judge is the cause: read the printed scores before changing the formula.

### Requirement types and near matches (S8-2)

Each requirement of a posting is read as one of three types, and only the right ones are scored.

| Type | Where it is checked | In the score |
| --- | --- | --- |
| **Skill** (tools, methods, knowledge) | matched against the CV's skills (below) | yes |
| **Spoken language**, with a level when the posting states one | against the CV's *Languages* section, with the level | yes, like a skill (required or preferred) |
| **Other** (degree, student status, portfolio, hackathon, work permit) | not checked | no: shown as information ("Also in the posting (not scored)") |

* The posting reading (`PROMPT_VERSION = job_posting_extraction_v2`) has two new lists,
  `language_requirements` (name, CEFR level or `null`, required or a plus) and `other_requirements`.
  The model is asked to use them, and the code does not rely on it: `requirement_types.py` moves
  a language or a non-skill found in the skill lists to the right list, by rules about the item
  (never about one posting). Nothing is dropped by the split.
* Grounding also covers the new lists: a language must be named in the text (in any of its Turkish
  or English names), a level must be written there (as `B2` or as a word such as "orta-üstü"),
  an "other" item must be stated. An invented level is dropped; the language stays.
* **Language check** (`app/services/languages.py`): names in Turkish and English (`Almanca` =
  `German`), levels read from a CEFR code or a word (`Orta-üstü (B2)`, `Ana dil (C2)`, `Native`).
  Listed with no required level: met. A required level needs a stated CV level that reaches it;
  a CV that lists the language without a readable level does **not** meet a required level
  (nothing is assumed), and the gap says what the CV does state. A language the CV does not list
  is missing. Every language requirement gives exactly one match, so none is dropped.
* **Near matches** (`app/services/embeddings/phrases.py`, after the exact match and before the
  embeddings): a requirement phrase that contains the CV skill's *distinctive* words matches it
  (`CLTV modellerinde gelişim` for `CLTV Modelleme`). The CV skill's distinctive words must all be
  in the phrase, they must cover more than half of the phrase's distinctive words, what is left
  must not be a skill of the dictionary by itself (`Java Spring` is not met by `Java`), and two
  different skills of the dictionary never match. Generic words ("data", "analysis",
  "development", "model") and one-letter names are never distinctive. The match is reported as
  `method: phrase`.
* The dictionary knows the Turkish and English forms of more business skills (customer lifetime
  value / CLTV / CLV, RFM, customer segmentation, churn). The judge prompt
  (`requirement_judge_v2`) states the same rule for the cases the wording rule leaves open.
* Anti-hallucination is unchanged: nothing matches without a skill, language or level written in
  the CV. A requirement nothing matches is shown as missing with the closest thing the CV has. The
  page offers an "I have this skill" box only for skill gaps and an "I have this language" box (with
  a level picker) only for language gaps; other requirements have none (S8-3, see "Job match").
* Decision to know: language requirements count in the score like skills. A missing required
  language is a missing critical requirement (penalty and ceiling as for a skill).
* Tests (S8-3): `tests/test_frontend_languages.py`, `tests/test_attested_languages.py`,
  `tests/test_salvage.py`.
* Tests: `tests/test_requirement_types.py`, `tests/test_languages.py`,
  `tests/test_near_matches.py` (every case of the failure set in `tests/match_failures.py`),
  `tests/test_match_requirement_types.py`, `tests/test_frontend_requirement_types.py`.

## Semantic matching

`app.services.embeddings` finds, for each job requirement, the most similar item of the CV, so that a
Turkish CV and an English posting can meet even when the words differ. It computes **one number per pair**
(a requirement and a CV item): the cosine similarity of their embeddings, 0.0 to 1.0. It does not build an
overall ATS score; that is the scoring engine's job (S2-5).

```python
from app.services.embeddings import build_semantic_matcher

matcher = build_semantic_matcher(settings)          # build ONCE and share it: its cache saves API calls
matches = await matcher.match(job.mandatory_skills, cv.technical_skills)   # lists of Skill (see above)
for match in matches:
    match.requirement, match.candidate, match.similarity, match.status, match.method
    # Skill("K8s")      Skill("Kubernetes")  1.0   "matched"  "exact"
    # Skill("veri ön işleme")  ...           0.93  "matched"  "semantic"
```

Each `RequirementMatch` has the requirement, its **highest-scoring CV counterpart** (reported even when it is
not close enough, so a report can say "closest: X"), the similarity, `status` (`matched` if the similarity
reaches the threshold, else `missing`) and `method`.

How a requirement is matched, in this order:

1. **Exact.** A CV item with the same canonical form (skill normalization) is the requirement: similarity
   1.0, no embedding needed. If every requirement is found this way, no embedding call is made at all.
2. **Semantic.** The remaining requirements and all CV items are embedded **together in one call**, and one
   matrix product gives every pair's similarity (numpy, no Python loops). A multilingual model puts a Turkish
   and an English phrase with the same meaning close together.
3. **Threshold.** `status` is `matched` when the best similarity is `>= SEMANTIC_MATCH_THRESHOLD` (or the
   `threshold=` you pass to `match`).

**False positives.** Embeddings place related things close together: `python` and `java` are both
programming languages. Two *different* skills of the synonym dictionary therefore never match each other,
whatever their vectors say (their similarity is set to 0.0); the normalization step keeps them apart for the
same reason. Names the dictionary does not know are decided by the threshold alone.

**Cache.** Vectors are kept in a bounded in-memory cache (`EMBEDDING_CACHE_SIZE`, least recently used goes
first), keyed by model and text, so common skills ("python", "teamwork") are embedded once. Texts that differ
only in case, spacing or the Turkish `i`/`ı` share a vector. Texts are the canonical forms of the skills.

**Calibrate the threshold with your model.** The default (`0.85`) is the value the task suggests, but the
right number depends on the embedding model: `text-embedding-3-small` often gives lower similarities for a
short translated phrase than for a long sentence, so `0.85` may be too strict. Measure it:

```bash
python -m scripts.calibrate_matching      # needs OPENAI_API_KEY; about 80 short texts, a fraction of a cent
```

It embeds 20 Turkish/English synonym pairs and 20 look-alike pairs, prints every similarity, the gap between
the two groups and a recommended `SEMANTIC_MATCH_THRESHOLD`; put that value in your `.env`. The unit tests
use a scripted provider and a toy multilingual model: they prove the pipeline (exact matches need no
embedding, the best candidate wins, the threshold is inclusive, known different skills never match, one
batched call, vectorized maths), **not** how good the real model is. That is measured by
`pytest --live tests/live/test_semantic_matching_live.py -s`.

Settings: `EMBEDDING_MODEL` (default `text-embedding-3-small`), `EMBEDDING_BATCH_SIZE` (256 texts per
request), `EMBEDDING_CACHE_SIZE` (5000 vectors), `SEMANTIC_MATCH_THRESHOLD` (0.85). Provider errors are the
AI provider errors of "LLM access" (`LLMUnavailableError`, `LLMConfigurationError`, ...), with the same
retries. Skill names are never logged. New dependency: `numpy` (`pip install -r requirements.txt`).

## Skill normalization

The CV and the job posting are parsed as their authors wrote them (`K8s`, `Yapay Zeka`). The matching
engine must not punish a candidate for using another word for the same skill, so every skill also gets
a **canonical form**: equal canonical forms mean the same skill.

```python
from app.services.skills import build_normalizing_cv_parser, build_normalizing_job_posting_parser

cv = await build_normalizing_cv_parser(settings, llm).parse(cv_text)         # -> NormalizedCV
job = await build_normalizing_job_posting_parser(settings, llm).parse(text)  # -> NormalizedJobPosting
job.mandatory_skills[0]  # Skill(original="K8s", canonical="kubernetes", resolution="dictionary")
```

The parsed `CV` and `JobPosting` stay exactly as extracted; the skills are kept beside them as
`Skill(original, canonical, resolution)`. The original wording is kept on purpose: the optimization step
(Sprint 3) should mirror the terminology the employer used.

| Rule | Example |
|---|---|
| Translations resolve to one form | `Yapay Zeka` = `Artificial Intelligence` = `AI` -> `artificial intelligence` |
| Abbreviations and spelling variants too | `JS` = `Javascript` = `Java Script`; `K8s` = `Kubernetes` |
| Similar but different skills never merge | `Java` / `JavaScript`, `C` / `C++` / `C#`, `SQL` / `MySQL` / `T-SQL` |
| A tool is never reduced to its language or field | `Pandas` stays `pandas`, never `python` |
| An unknown tool is kept as written | `Acme Internal Tool` -> `acme internal tool` (`resolution="unchanged"`) |
| Canonical forms are lowercase and trimmed | enforced by the `Skill` model |

**How a skill is resolved**, in this order:

1. **Dictionary** (`app/services/skills/synonyms.json`, about 240 standard skills and 380 other names,
   technology and business, Turkish and English). Instant, free, always the same answer. Names are compared
   by a *key* that ignores case, spaces, hyphens, dots, Turkish letters and accents (`Java Script` =
   `JavaScript`), but keeps `+` and `#` (`C` != `C++`). The file is checked when it is loaded: a name
   that belongs to two skills is an error, so the list cannot silently merge `Java Script` into `Java`.
   Extend it by adding entries; each entry has a `scope`.
2. **Model (optional, one request per CV or posting).** Names the dictionary does not know are sent
   together to a low-temperature model that may only match them to a *general* standard skill (a method, a
   business or soft skill, a spoken language: `scope: general`), and only if it is the same skill under another
   name. Technologies (`scope: technology`) are never offered to the model: that is where over-normalization
   hurts most. The answer is checked in code before it is used: it must be a name from the list, and a
   match that looks like a merge of similar names (`java`/`javascript`) or a generalization (`machine learning
   algorithms` -> `machine learning`) is thrown away. If the model call fails for any reason, the skills simply
   stay as written: normalization never breaks the pipeline. Answers, including "no match", are remembered in
   memory, so a name is asked once.
3. **Unchanged.** Everything else keeps its wording.

Both parsers normalize all skills of a document in a single batch, so there is at most one model request per
document, and none when the dictionary knows every skill. A canonical form that appears twice in a list (`JS`
and `Javascript`) is kept once, and a posting skill that is mandatory is not repeated as preferred.

Settings: `SKILL_LLM_FALLBACK_ENABLED` (default `true`; `false` = dictionary only: local, free, deterministic)
and `SKILL_LLM_MAX_TERMS` (default 40: names per request; the rest stay unchanged). The prompt has a version
(`PROMPT_VERSION`).

**Limits.** The dictionary decides what counts as the same skill, so a synonym it does not know stays apart
until it is added (or the model matches it). The model path cannot be proven by unit tests; measure it with
`pytest --live tests/live/test_skill_normalization_live.py -s` (specific tools and look-alikes must come out
unchanged). `scripts/try_skills.py` lets you try any list of skills:

```bash
python -m scripts.try_skills "K8s" "Yapay Zeka" "Java Script" "Java" "Acme Internal Tool"
python -m scripts.try_skills --file local_data/beceriler.txt
python -m scripts.try_skills --model "Çevik Metodolojiler"   # also asks the model (needs OPENAI_API_KEY)
```

## Trying everything on your own CV

`scripts/try_cv.py` runs everything built so far on a real PDF CV (needs `OPENAI_API_KEY` in your
local `.env`; copy `.env.example` to `.env` first):

```bash
python -m scripts.try_cv "C:\path\to\my_cv.pdf"
python -m scripts.try_cv my_cv.pdf --show-text           # also print the text read from the PDF
python -m scripts.try_cv my_cv.pdf --fix local_data/fixes.json
```

It reads the PDF (S1-1), parses it with the LLM (S1-3), prints a summary of what was found and
writes `local_data/<name>.text.txt` and `local_data/<name>.cv.json`. With `--fix` it also applies a
corrections file (S1-4, a JSON list such as `[{"op": "set", "path": "/contact/phone", "value": null}]`),
prints the change log and writes `<name>.corrected.json` and `<name>.changes.json`.

**Fidelity report.** The most useful part: for every extracted bullet point, skill, company,
school, name and e-mail it checks whether the value really occurs in the PDF text (case,
Turkish `i`/`ı` and line breaks are ignored). Values that do not occur were changed, translated
or invented by the model and are listed with their path (`/skills/technical_skills/5`). Limits:
it is a substring check, so a very short value (a skill such as `R`) can match inside another
word; and a value found in the text can still sit in the wrong field.

**Privacy.** The CV text is sent to the OpenAI API with your own key (the script asks for
confirmation first; `--yes` skips it). The application writes no CV content to its logs; the
output files contain your personal data and go to `local_data/`, which git ignores. Never commit
or share them.

### Trying a job posting

`scripts/try_job.py` does the same for the job posting parser. Copy the text of a posting you found
(nothing is fetched from any website), paste it into a text file saved as UTF-8, and run:

```bash
python -m scripts.try_job local_data/ilan.txt
python -m scripts.try_job ilan.txt --show-text
```

It prints the title, the minimum years and the three skill lists, and writes
`local_data/<name>.job.json`. Check that mandatory and preferred skills are in the right lists,
that nothing from the company description or the benefits appears, and read the log line's
`removed=`: above 0 means the model invented something and the grounding check dropped it. The text
is sent to the OpenAI API with your own key (the script asks first; `--yes` skips it).

## Golden set

`tests/golden_set/` holds the ground truth for the matching and scoring engine: 15 synthetic CV
and job posting pairs with the expected score range, the missing critical skills and the
traffic-light status (`golden_set.json`), plus the tooling around it. Labels are checked against
the texts they describe, and a privacy check keeps everything recognisably fictional.

```bash
python -m tests.golden_set                       # validate the file and print a summary
python -m tests.golden_set --matcher pkg.mod:fn  # evaluate an engine against it (from S2-5 on)
```

See [`tests/golden_set/README.md`](tests/golden_set/README.md) for the labelling rules, how to add
a case and how to plug the engine in.

## Run

```bash
uvicorn app.main:app --reload
```

Check it: `curl http://127.0.0.1:8000/health` returns `{"status":"ok","version":"0.1.0"}`.
Interactive docs: http://127.0.0.1:8000/docs

## Hirelign web app (PWA, `web/`)

Hirelign is the name of the application; CookiEZ is the project. The app is plain HTML, CSS and
JavaScript (no build step, no framework) in `web/`, and the API server serves it at `/panel/` (the promotional site, `site/`, is at `/`): the same
origin, so there is no CORS to set and no address to configure. It is a PWA: a browser can install
it as an app, on a computer and on a phone. The Streamlit interface (`frontend/`) still works; it is
the older client and is no longer where the design lives.

```powershell
uvicorn app.main:app --reload      # then open http://localhost:8000/panel/
```

`WEB_ENABLED=false` serves the API alone. `/docs` stays where it was.

**What it does.** After sign-in and the consents, a three-step introduction (save a CV, install the
extension, the panel) is shown once. The panel searches postings for the saved CV and lists the saved
and the applied postings; a posting opens with its score, what lowers it and the criteria that are met,
and a CV tailored to it can be made **in every band** (a missing skill is never written into it) and
downloaded as a PDF. The menu also has the profile (CV, alert, usage, password, consents, export,
deletion), the skill set, interview practice, plans and the introduction. A posting text can be pasted
by hand. Pages are addresses after `#` (`js/router.js`). It has a light and a dark theme, Turkish and
English texts, and an opening animation (`?intro=0` to never show it).

**Install it.** Desktop Chrome or Edge: the install icon in the address bar, or the "Install the
app" button of the page. Android Chrome: the same button, or menu, "Install app". iPhone Safari:
Share, "Add to Home Screen". A browser installs a PWA only from `https://` or `http://localhost`
(a service worker needs a secure context). To show it on a phone, open the server through an
HTTPS address: a tunnel (`cloudflared tunnel --url http://localhost:8000`, or ngrok) or a deployed
server. Over plain `http://<laptop-ip>:8000` the page works in the phone's browser but cannot be
installed. The installed app is a shell around the page: it needs the server, because the work (the
AI calls) happens there. A real `.exe` or `.apk` can wrap the same page later (Tauri, Capacitor).

**Privacy notice (KVKK / GDPR).** On the first visit, after the opening, a dialog explains what the browser stores (no cookies, no trackers) with the full KVKK notice one click away. "Accept" keeps the theme and language; "Necessary only" erases and stops saving them. The answer is kept under `hirelign.notice`, and "Privacy and cookie settings" (sign-in page, privacy card) reopens it. The data-controller name and contact in the KVKK text (`kvkk1` in `web/js/i18n.js`) are a placeholder: the operator must fill them in before real users.

**Privacy.** A CV the person saves is kept whole, encrypted, in the account (the vault); a posting text, the uploaded PDF, a tailored CV and interview answers are not kept, and nothing of them is ever put in the browser's storage. The browser stores small things only: the interface language and the theme (only after "Accept"), the notice answer, and the sign-in token (this tab only, forgotten when it closes). The service worker
caches the files of the app, never an API call. The page's Content-Security-Policy allows no other
origin and no inline script; text from the API is always put in the page as text, never as markup;
there are no fonts, scripts or trackers from outside.

**Files.** `web/index.html`, `css/app.css` (both themes, the opening animation), `js/app.js` (the
screens), `js/api.js` (the calls and their error messages), `js/panel.js`, `detail.js`, `tailor.js`, `paste.js`, `skills.js`, `onboarding.js`, `menu.js`, `router.js` (one page or part each: pure drawing, tested with `node --test web/tests/*.mjs`), `js/cvedit.js` (the editable draft of a CV and its validation, pure, tested with `node --test web/tests/cvedit.test.mjs`), `js/editor.js` (the review and edit screen), `js/i18n.js` (the texts), `sw.js`,
`manifest.webmanifest`, `icons/`. The server side is `app/web.py` (static files with the PWA
headers). `tests/test_web_app.py` checks the serving, the manifest and icons, the policy, that no
script loads from outside or writes markup, that no CV is stored in the browser, that both
languages have the same texts, and runs the JavaScript tests when `node` is installed.

## Web interface (Streamlit, `frontend/`)

A separate program from the API: it only talks to it over HTTP (`frontend/` imports nothing
from `app/`). Start the API, then the page, both from the project folder:

```bash
uvicorn app.main:app --reload                 # terminal 1: the API on port 8000
streamlit run frontend/app.py                 # terminal 2: the page on http://localhost:8501
```

(The script is `frontend/app.py`, not a top-level `app.py`: the API is already the package `app/`,
and a file of the same name next to it would shadow it.)

The page has a sidebar (the backend address, the language of the results, the sign-in, the privacy
policy, **Privacy & Data**, "Sign out and clear my data") and a main area that stays closed until the person has signed in and agreed to the policy (see "Consent and Privacy & Data"), then shows four tabs, in the order of the work:
**Upload and parse** (a drag-and-drop box for one PDF, the *Parse CV* button, a JSON preview),
**Review and edit** (check and correct what was read, see below), **Job match** (see below) and **Results** (optimize the CV, read the cover letter, download the PDF; see "Results"). There is no API key to type in: the page signs in to the API with an account (an operator
opens it with `scripts/create_user.py`).

| Step | What happens |
|------|--------------|
| Sign in | `POST /api/v1/auth/login`; then `GET /api/v1/consent/me` to see where the account stands on the privacy policy |
| Accept the policy | A blocking consent screen in the main area (a checkbox and *Accept and continue*, `PUT /api/v1/consent/me`) when the version in force is not yet accepted; nothing else is drawn until then |
| Delete My Account & Data | Two separate clicks, then `DELETE /api/v1/users/me`; the whole session is emptied (see "Consent and Privacy & Data") |
| Choose a file | PDF only (`.pdf`, and the content must start with `%PDF-`), non-empty, at most `FRONTEND_MAX_UPLOAD_MB` (default 5). Anything else is refused on the page, before any request |
| Parse CV | The file goes as `multipart/form-data` to `POST /api/v1/cv/parse` from memory (`BytesIO`); the answer is a JSON object |
| Review and edit | The parsed CV is shown as a form; *Save changes* or *Confirm & Continue* replaces the CV in the session with the corrected one (see "Review and edit"). No request is made |
| Analyze Match | The parsed CV and the pasted job description go as JSON to `POST /api/v1/match/analyze` (see "Job match") |
| Optimize My CV | The CV and the posting *as `/analyze` read it* go to `POST /api/v1/match/optimize`; the answer (the tailored CV, the score uplift, the cover letter) is kept in the session (see "Results") |
| Download ATS PDF | The tailored CV goes to `POST /api/v1/cv/render`; the PDF bytes are kept in the session and offered with `st.download_button` |

What survives a rerun (Streamlit runs the script again on every click) lives in
`st.session_state`, set up once by `flow.init_state`: the access token and when it runs out, where
the account stands on the policy, the chosen file (bytes in memory) and the parsed CV. Moving between
tabs, or pressing another button, loses nothing, and *Parse CV* can be pressed again without
uploading again. When the token runs out (or the API refuses it) the sign-in ends but the file and
the result stay: the same account signing in again carries on, **another account** gets an empty
session. *Sign out and clear my data* empties everything, including the file chooser.

### Review and edit

A parse can be wrong or incomplete, and the analysis is only as good as the CV it gets. The **Review and
edit** tab shows everything that was read as a form: the contact details, the summary, the two skill
lists, the skill groups, and every work experience, education, project, certification, language,
leadership and volunteering and reference entry (S7-3 added the last two, the groups and the new fields below).

| What | How it is shown |
|---|---|
| Contact, dates, names, GPA, links | one-line text boxes (dates: `YYYY-MM`, or `Present`) |
| Summary | a multi-line box, **one point per line** makes a bulleted summary (a pasted `•` or `- ` and blank lines are cleaned); one line stays a paragraph |
| Project description | a multi-line text box |
| A position's subtitle; a project's role, organization or supervisor, start and end date | one-line text boxes (a project's dates follow the date rules) |
| Leadership and volunteering | entries with organization, role, dates and points; one of organization or role is needed |
| References | entries with name, title, organization, e-mail and phone; the name is needed. The tab says they are never sent to the AI that rewrites the CV and never logged |
| Skill groups | optional; one expander per group with a name and one skill per line, *Remove this group*, and an empty one to add a group |
| Bullet points, notes, technologies | one text box, **one item per line** (a pasted `•` or `- ` is cleaned) |
| Technical and soft skills | an `st.data_editor` table: add a row, edit a cell, select a row and press Delete |
| Every list of entries | one expander per entry with a *Remove this entry* box, and one empty expander at the end (*Add a ...*) to add an entry |

The whole editor is one `st.form`: typing, adding or removing does not rerun the page, and **nothing reaches
the CV in the session until a button is pressed**.

* *Save changes* replaces the parsed CV with the corrected one and says which sections changed.
* *Confirm & Continue* does the same, marks the CV as confirmed and opens the **Job match** tab (the tab is
  chosen in `frontend/ui.py` before the tabs are drawn, from the `goto_tab` flag).
* *Discard unsaved changes* throws away what was typed. Leaving the tab without saving does the same in
  effect: the analysis always uses the saved CV. After a parse, a save or a discard the form starts again from
  the saved CV (a counter in the widget keys, so old text never comes back).
* The Job match tab reminds you until the CV is confirmed (it does not block the analysis). Changing the CV
  after the analysis marks that result as out of date, like a changed job text.

**A CV that the backend would refuse cannot be saved.** The backend answers HTTP 422 to a CV with an unknown
key, a text where a list belongs, or an entry that names nothing. The form never edits the dictionary: it
reads the parsed CV into a draft in which every field of the schema exists with the right type
(`frontend/cv_edit.py`, `draft_from_cv`), and builds a **new** CV from what was typed (`build_cv`), always
with every key. If a rule is broken nothing is saved and the message names the entry
("Education entry 2: fill in the institution or degree or field of study, or remove the entry"):

| Rule | Why |
|---|---|
| A work experience needs a company or a job title; an education entry an institution, a degree or a field of study; a project, certification or language needs a name | the same as `app/schemas/cv.py` |
| A field at most 2,000 characters, a line 1,000, 50 lines per field, 100 skills of 100 characters, 50 entries per section | keeps one request small |
| An entry whose fields are all empty is dropped | a cleared entry is a removed entry |
| A skill written twice (any case) is kept once | |

A date that is not `YYYY`, `YYYY-MM` or `Present`, and an entry that starts after it ends, are **kept but
flagged** ("Worth a second look"): the backend accepts any text there, but only readable dates count towards
the years of experience. The rules are copied by hand because `frontend/` never imports the API; a test
builds random forms and checks that whatever `build_cv` accepts, the real schema accepts, and a test with the
real API over a socket checks that a corrected CV is analysed while a wrongly shaped one is refused.
Markup in a name (`**x**`, a link) is escaped wherever it is shown. Nothing typed is logged or written to disk.

**The new keys are only written when needed (S7-3).** A CV made before schema v2 has no `references`,
`leadership_and_volunteering`, `skills.categories`, subtitle, role or project dates. The form edits all of them
but writes such a key back only if the CV had it or the person filled it in. The draft remembers this
(`EXTRA`, for each entry and for the whole draft), so pressing *Save* on a CV that has not changed is still
"no changes", and a CV that had `references: []` keeps it. Anything the CV does not have as a field of the
schema is dropped as before.

**The skill list is the truth for the groups.** A group shows listed skills only (the schema prunes the rest, S7-1).
So a skill you took out of the technical skills table leaves its group; a skill you type in a group that was never
in the list is new, so it is added to the list and the page says so ("Docker added to your technical skills");
a group left with no skills is left out, and a group with skills but no name is refused
("Skill group 3: fill in the name, or remove the group."). Skills a group adds count towards the 100-skill limit.

**Corrections by path (S1-4).** `CVCorrectionService` works on JSON-pointer paths over the dumped CV, so it handles
the new sections with the same bounds, error messages and atomic batches, without a line of its own for them:
`set /references/0/name`, `add /leadership_and_volunteering/-`, `remove /skills/categories/1`,
`move /references/1 -> /references/0`, `set /projects/0/start_date`. An error names the exact field
(`/references/2/name: Field required`, `/leadership_and_volunteering/1: ... at least one of organization or role is
required`) and never quotes a submitted value. The original CV object is never changed; the service returns a new one.

### Job match

The **Job match** tab opens once a CV is parsed: before that the text area is locked and says so.
Paste the posting (at least `FRONTEND_MIN_JOB_TEXT_CHARS` readable characters, at most
`FRONTEND_MAX_JOB_TEXT_CHARS`: the API's own 20 and 15,000), then press *Analyze Match*. The button
is disabled until the text is usable, and **while the call runs it and the text area are disabled
and a spinner shows**: the click first sets a flag and reruns, so a second click cannot start a
second call. The answer is kept in `st.session_state.match_results` (a `MatchResult`, see
`frontend/match.py`), so it survives reruns and tab changes. If the CV, the text or the language
changed since the analysis, the result stays on screen with a note that it is out of date.

| What the page shows | From |
|---------------------|------|
| The score and a badge with words (not only color): 🟢 Strong match, 🟡 Possible match, 🔴 Poor match | `scoring.score`, `decision.color_code` |
| The decision message in a green, yellow or red callout (`st.success` / `st.warning` / `st.error`) and what happens next (optimization open, or locked) | `decision.user_message`, `optimization_allowed` |
| Required and preferred skills met, and the experience check, as figures | `scoring.breakdown` |
| **Missing critical skills** in a red box (`st.error`) and **Points to improve** in a yellow one (`st.warning`); a green note when a list is empty | `missing_critical_skills`, `improvable_points` |
| "Closest things in your CV" (an expander): for each gap, the nearest item of the CV and how similar it is | `scoring.breakdown.gaps` |

**Skills, languages and other requirements (S8-3).** The page separates the posting's requirements into three
kinds. **Skills** (Kubernetes, C++) get the box *I have this skill*. **Spoken languages** (German B2) get the box
*I have this language* and a **level picker** (A1 to C2, each with a hint) that starts at the level the posting
asks for; if the posting names no level the picker is empty and a ticked language **without a level is not added**
("Choose your level for ..."). The level is the person's choice, never a guess. **Other requirements** (a degree, a
portfolio, a hackathon) are listed as information ("Also in the posting (not scored)") with **no box**. One
button, *Add the ticked items and update the score*, adds the ticked skills to the skills list and the ticked
languages (with the chosen level, in the CV's own format) to the Languages section, marks both as confirmed, and
analyzes the posting again. Nothing is added without the click; only an offered item can be added; Experience,
Projects and the summary are never changed. The same flow, step by step, for skills:

**Skills the posting asks for that are not in your CV (S7-6).** After an analysis the page lists every
requirement the CV lacks (the `gaps` of the breakdown; required ones first), each with a checkbox **"I have
this skill"** (all start unticked, in a form: ticking sends nothing). *Add the ticked skills and update the
score* adds **only the ticked ones** to the technical skills and marks them in `skills.user_attested`, then
analyzes the posting again, so the score is recalculated with them (a caption says "This score was calculated
with N items confirmed by you"). **Nothing is ever added on its own**: no tick, no skill; only a skill that was
offered can be added; a skill the CV already lists, one that is longer than 100 characters and one beyond the
100-skill limit are not offered. A confirmed skill is a person's word, not something the CV shows, so it is
*listed* but never *written about* (see "Confirmed skills" below). The *Review and edit* tab keeps the
confirmation until the person takes the skill out of the list. The list is hidden while the analysis is out
of date (it belongs to the text that was analyzed). Results shows "**Confirmed by you:** ..." and the
comparison marks them "(confirmed by you)"; the PDF lists them like any skill, with no label.

**The color is the backend's.** The traffic light is decided by the API (`decision.color_code`; its
limits are settings of the installation, and it is the same decision that locks the optimization),
so the page shows that color and never works it out from the number. `frontend/traffic.py` has a
score-to-band helper only for an answer that comes without a color; its limits are the backend's
defaults (red 0-64, yellow 65-79, green 80-100, from the S2-6 card) and a test keeps the two in step.

**Posting text is shown as text.** The skills come from a posting somebody else wrote, so before
they go into markdown every character with a meaning is escaped (`frontend/markdown.py`): a skill
cannot draw an image, a link, a color or a formula.

**A failed analysis keeps everything.** The posting being refused (422), an error of the
installation (500, for example no API key), the AI service being down (502/503) or the backend being
unreachable is one friendly `st.error`; the CV, the file and the earlier result stay, and the button
is free again. Submitting a posting only reads the CV: it never clears it.

The *Language of the results* box in the sidebar is sent as `language` (`tr` or `en`): it sets the language
of the messages the analysis writes, **the cover letter and the PDF headings**, not of this page. It starts on
**Automatic**: the language follows the job posting you pasted (`frontend/languages.py: detect_language`, plain
word counting on your machine: common Turkish and English words, and a little weight for Turkish letters), so an
English posting gets an English cover letter and English headings. A text too short to tell, or a tie, uses
Türkçe (the API default). Choosing Türkçe or English in the box always wins. Only the code (`tr`/`en`) is kept in
the session, never the posting; signing out clears it.

**Nothing is written to disk.** The upload is read into memory by Streamlit and handed to the HTTP
request as a `BytesIO`; `frontend/` has no code that opens a file for writing, creates a temporary
file or caches to disk (a test reads the source to prove it, and another runs a whole session with
`open` and `tempfile` guarded). The real file name is not sent either (the API gets `cv.pdf`). The
password box has no widget key, so the password is not an entry of the session state. Streamlit's
usage statistics are off and its error details are hidden (`.streamlit/config.toml`).

**Errors never reach the person as a Python trace.** Every failed call becomes one friendly
`st.error` message (`frontend/client.py` turns each outcome into a `BackendError`): backend not
reachable (names the address), too slow, wrong password, session ended, privacy policy not accepted,
a refused upload (the API's own safe message: too large, not a PDF, not a CV), an AI outage
(502/503/504: "temporarily unavailable"), any other 5xx (a fixed sentence and the request id),
an answer the page cannot read. Redirects are not followed, so the token cannot be sent elsewhere.

### Consent and Privacy & Data

**The gate.** `flow.gate` decides what the main area may show, from the backend's answer (not from a flag
the page could set itself): *signed out* shows only a sign-in prompt and how data is handled; *signed in,
policy not accepted* shows only the **consent screen**; *signed in, standing unreadable* (the backend
could not be asked) stays shut with a *Try again* button (it fails closed); only an account that has
accepted the version **in force** sees the tabs. `render_main` calls `st.stop()` for every other case,
so no file chooser, no tab and no call to the analysis API is even drawn before the consent. A new
policy version closes the gate again at the next check.

**The consent screen** says how data is handled (the CV is read in memory and never written to a disk;
its text goes to the AI service for that analysis only; the server keeps only what an analysis cost,
never a text; deletion at any time; KVKK and GDPR), then a checkbox ("I agree to version ... of the
Privacy Policy and Terms") and **Accept and continue**, disabled until the box is ticked. Ticking sends
nothing: the click sends `PUT /api/v1/consent/me` with the version in force, and only the backend's
answer opens the page. The box is keyed to the session generation, so the next person who signs in
never finds it already ticked. (The backend, not a session flag, is the record: that is why there is no
`consented` key in `st.session_state`.)

**Privacy & Data** is a sidebar section for any signed-in account, also one that has not agreed yet
(the right to be forgotten does not wait for a consent): an expander on what is kept, and
**Delete My Account & Data**.

**Deleting takes two explicit actions.** The first click only shows a red *Are you sure? ... cannot be
undone* with **Yes, permanently delete everything** and **Cancel**; it sends nothing. `flow.delete_account`
refuses to run unless the first action armed it, so no single click can send the request; it disarms
before it asks, so a failed attempt needs both clicks again. On success (`204`) it empties the whole
session (login, file, parsed CV, posting, analysis, optimized CV, letter, PDF, company name, the text
boxes) and the page is the first screen again, with a one-time note that the account was deleted.
If the backend does not confirm (no connection, an expired login, an error) **nothing is cleared**:
the person still has their work and a message says what happened.

### Results

The **Results** tab opens on a finished analysis (the *Continue to Results* button of the Job match tab
leads here). Before that it says to analyze a job first; after a **red** analysis it stays closed
with the reason (the backend refuses to optimize a red score, and so does the page).

1. Optionally type the company name (it is used in the cover letter), then press **Optimize My CV**.
   The click sets a flag and reruns, so the button is off while the work runs and a second click
   cannot start a second (costly) call. A `st.spinner` ("Optimizing CV & Generating Cover Letter...
   This may take a minute.") covers the wait.
2. The answer is kept in `st.session_state` (`optimize_result`, a `frontend.optimize.OptimizeResult`):
   moving between tabs or touching any other widget does **not** call the optimization again.
3. What is shown:

| What | From |
|------|------|
| **Score before / after** as two metrics, with the difference in points (for example 65 / 100 to 90 / 100, +25 points), a sentence about it, the skills that were surfaced from your own experience, and a warning if some keyword is repeated more than a natural CV would | `outcome.uplift` |
| **Before and after** (S7-5): the original on the left, the tailored on the right (`st.columns(2)` inside an expander) for the summary (several points are shown as a list), every position, **every project** (with its role, supervisor/organization and dates), every **leadership and volunteering** entry (with its dates) and the **skills** by group; an entry that did not change says so. **References** are only counted ("printed exactly as you wrote them, never rewritten"): they are not shown again | the original `parsed_cv` and `outcome.cv`, read separately |
| **A short note** when some items went back to the original text because the rewrite could not be verified ("2 items could not be rewritten safely and stayed exactly as in your original."); no note when there are none. A second line says which ones (S8-3): "Back to the original: Summary; Experience 2; Experience 1, bullet 3" | `outcome.tailoring.fallback_items` (S7-2), `fallback_where` (S8-3) |
| **Confirmed by you** (S8-3): the skills and languages the person confirmed, and "The score was calculated with N items confirmed by you." | `outcome.cv.skills.user_attested`, `user_attested_languages` |
| **Cover letter** in an editable `st.text_area` (your edits survive other clicks), with a *Download cover letter (.txt)* button that downloads **what is in the box**; a warning when the letter is a plain template | `outcome.cover_letter` |
| **ATS-friendly PDF**: *Prepare ATS PDF* asks the backend to render the tailored CV (`POST /api/v1/cv/render`, with the references choice below), then *Download ATS PDF* hands the bytes to the browser. A line says whether the references are included | `outcome.cv` |

**The original is never overwritten.** `parsed_cv` is only read: the tailored CV is stored beside it
(`optimize_result.cv`) and the comparison builds new values from the two. A test checks the
original is equal before and after an optimization.

**The PDF is made on request, once per CV.** `st.download_button` needs the bytes before it is drawn,
so rendering is a separate step (*Prepare ATS PDF*); the bytes are kept in the session and a new
optimization drops them, so a PDF of an earlier version is never offered. Nothing is written to disk.

**The references choice (S7-5).** When the CV has references, the *Review and edit* tab shows the checkbox
**Include references in the PDF** (on by default; no references, no box). It sits outside the form, so a click
counts at once and changes nothing in the CV. The choice is kept in the session (`include_references`) and sent as
`include_references` with the render request. It survives reruns, saving the form and a run in which the box is not
drawn. If the choice (or the language) changes after a PDF was prepared, that PDF is **stale**: it is not offered
any more, a note says to prepare it again, and the next *Prepare ATS PDF* asks the backend again. The choice means
nothing for a CV without references, so it never makes a PDF stale there. *Sign out* and *Delete My Account & Data*
reset it (with every other key of the session) to the default.

**What the backend may answer instead.** `fallback` (the model could not give a clean rewrite: the
original CV is kept, a warning is shown, no uplift is claimed), `unchanged` (nothing to rewrite), a
cover letter that is a template (`fallback`, with its warning) or missing (`unavailable`). Each is
shown for what it is; none is dressed up as a success.

**A long wait is not an error.** The optimization is several model calls in a row. The backend gives it
up to `MATCH_TIMEOUT_SECONDS` (120); the page waits `BACKEND_OPTIMIZE_TIMEOUT_SECONDS` (180, and never
less than `BACKEND_TIMEOUT_SECONDS`), so the backend's own answer arrives before the page gives up.
If the result is for an earlier CV, job or company name, it stays on screen with a note.

**The STAR wording** is the backend's: the page shows the rewritten bullets as they are and does
not label or re-judge them.

Settings of the page:

| Variable (`.env` or environment) | Default | Meaning |
|----------------------------------|---------|---------|
| `BACKEND_URL`                    | `http://localhost:8000` | Where the API listens. A plain `http://` address beyond this machine shows a warning: use `https://` |
| `FRONTEND_MAX_UPLOAD_MB`         | `5`     | The page's file size limit. Streamlit enforces its own in `.streamlit/config.toml` (`maxUploadSize`, also 5): change both together. The API has its own (`MAX_PDF_SIZE_MB`, 10) |
| `BACKEND_TIMEOUT_SECONDS`        | `120`   | How long the page waits for the API: a CV goes through a language model |
| `BACKEND_OPTIMIZE_TIMEOUT_SECONDS` | `180` | How long the page waits for the optimization (the longest call); never less than `BACKEND_TIMEOUT_SECONDS` |
| `FRONTEND_MIN_JOB_TEXT_CHARS`    | `20`    | The shortest job description the page sends (readable characters, white space not counted) |
| `FRONTEND_MAX_JOB_TEXT_CHARS`    | `15000` | The longest; the text area stops there. Keep it at or below the API's `MAX_JOB_TEXT_CHARS` |

Requirements: `requirements-frontend.txt` (included by `requirements-dev.txt`). Streamlit is pinned
to 1.65.0, the newest release that still runs on Python 3.10; the API's own
`requirements.txt` does not include it. The browser never talks to the API (Streamlit does, from
its server), so no CORS setting is needed for the page.

## Test and lint

```bash
pytest -n auto                     # the whole suite, in parallel: the gate before a push
ruff check .
black --check .
mypy
```

### Running the tests faster (S8-0)

The suite has about 7,400 tests and takes five minutes in one process. Most of that time is in
a few kinds of file, so there are three ways to run less or to run it side by side. The full run
stays the gate before a push, and it gives the same answer in every way below (checked: the same
tests pass and the same ones fail, serial and parallel, on Python 3.10, 3.12 and 3.13).

| What you want | Command | Time (the author's 2-core sandbox) |
|---|---|---|
| The tests of the files you changed (the check of a card) | `pytest --changed` | seconds to a minute |
| Every test except the slow files | `pytest -m fast -n auto` | about 30 s (51 s in one process) |
| Everything, side by side | `pytest -n auto` | about 2.7 min (5 min in one process) |
| Everything, one process (for a failure you want to follow) | `pytest` | about 5 min |
| Only the slow files | `pytest -m slow -n auto` | the rest of the full run |

* **`--changed`** asks git which files are changed or new (`git status`; work already committed is
  not included) and runs the test files that belong to them: a changed test file; a changed module
  runs the tests that name it or import from its package; a changed test helper runs the tests that
  import it; a changed template or data file runs the tests that name it; `tests/conftest.py`,
  `pyproject.toml` and the `requirements` files run everything; text files run nothing. It looks
  one step far, so it is the quick check of a card, not the gate. It works together with `-n` and
  `-m`. Its rules are in `tests/changed.py`.
* **`-n auto`** needs `pytest-xdist` (in `requirements-dev.txt`). Each worker is a Python process
  of its own with about 300 MB when it runs the page and PDF tests: on a computer with little
  memory use `-n 4` (or `-n 2`) instead of `auto`.
* **`-m fast` / `-m slow`**: every test file is one or the other, decided by `tests/speed.py`: the
  files whose tests add up to more than three seconds (real PDFs, the whole API, the Streamlit
  pages, tests that start another program, and `tests/integration/`) are `slow`. A new slow file is
  added to that list; a test fails when a name on it no longer exists.

What was measured (`pytest --durations=0`, Python 3.12, one process, 317 s in all; the 24 slowest files
hold 255 s of it (the biggest are below), all the other test files together about 46 s):

| Slowest files | Time | Why |
|---|---|---|
| `tests/integration/test_ats_roundtrip.py` | 32 s | 46 CVs through the real PDF engine and back |
| `tests/test_pdf_render.py` | 25 s | the real PDF engine |
| The page tests: `test_frontend_results_app.py` 24 s, `test_frontend_references_app.py` 18 s, `test_frontend_match_app.py` 14 s, `test_frontend_editor_v2_app.py` 10 s, `test_frontend_editor_app.py` 9 s, `test_frontend_app.py` 6 s | 81 s in all | Streamlit `AppTest` runs the whole page script on every click |
| The API tests: `test_match_api.py` 18 s, `test_cv_upload_api.py` 18 s, `test_auth_api.py` 14 s, `test_consent_api.py` 8 s | 58 s in all | the whole API through the test client |
| `tests/test_frontend_contract.py` | 10 s | page and API together, with a real PDF |

No test was removed or made weaker to gain speed. If you want to know where a new slowdown is:
`pytest --durations=25`.

How the parallel run is kept safe, and what to keep in mind when you write a test:

* **Every worker collects the same tests.** A test name that holds a random value (a
  `uuid.uuid4()` in `@pytest.mark.parametrize`, or a value computed from the clock) is different
  in each worker, and `pytest -n` stops with "Different tests were collected". Use a fixed value.
* **Every worker has a temp folder of its own** (`tests/conftest.py`, `pytest_configure`): the tests
  that look at what a conversion leaves in the temp folder would otherwise see the files of another
  worker. The folder is removed when the run ends (if you stop a run with Ctrl+C a leftover
  `cookiez-gw...` folder may stay in your temp folder: delete it).
* **The disk guard (`tests/disk_guard.py`) works in each worker**: it is an audit hook of the
  Python process, and each worker is a process.
* **On Windows the PDF engine is found by every worker**, because a worker is started from the
  same window and inherits its variables: set `PATH` and `WEASYPRINT_DLL_DIRECTORIES` as in
  "Installing the PDF engine" before you run `pytest -n auto`.

### End-to-end fidelity (S7-7)

Three layers prove that the optimized CV loses nothing. None needs an OpenAI key (the model and the
embeddings are fakes) and all data is synthetic (`tests/fidelity_samples.py`):

| Test | What it does |
|------|--------------|
| `tests/integration/test_fidelity_golden.py` | The **golden test**: a synthetic full CV (every section of schema v2) goes through the real API: PDF upload and parse, analysis, a confirmed skill, the optimization with all its validators, `POST /cv/render`, and then the **text of the PDF** is read. Every number, every date (as the template writes it), every section and every value of the original is found in it; no number appears that the original does not hold; the references are in the PDF and, with `include_references: false`, only they are missing. It holds the **regression test of the original bug** too: summary points are separate list lines (never `• a • b` in one line), the leadership section, the references (last) and the project role and dates are in the PDF. Needs the PDF engine: it is skipped where WeasyPrint cannot load (`REQUIRE_PDF_ENGINE=1` makes that a failure). |
| `tests/test_frontend_whole_flow.py` | The **whole web flow** on the fake backend, in Streamlit's own test runner (the script a browser runs, without a browser): sign in, upload, parse, review and confirm, match, tick a missing skill, optimize, prepare the PDF with and without the references, sign out. It checks what each step sends and keeps, with disk writes forbidden. |
| `tests/test_attested_skills.py`, `tests/test_frontend_attested.py` | The confirmed skills: unticked never appears, ticked appears marked, the validator still rejects everything else. |

The browser itself (rendering, clicks) is not automated here: use the checklist below.

### Manual checklist: run it on a real CV

Do this with **your own CV** after a change to parsing, optimization or the PDF. Use a test account; delete
the account afterwards (*Delete My Account & Data*). A real CV goes to the LLM provider: set
`LLM_ZDR_CONFIRMED` only if your agreement allows it.

1. Start the API (`uvicorn app.main:app --reload`) and the page (`streamlit run frontend/app.py`), sign in, accept the policy.
2. **Upload** your CV and press *Parse CV*. In *Review and edit* check, against the original, that nothing is
   missing: summary (one point per line), every position with its subtitle and dates, every project with role
   and dates, leadership and volunteering, skills (and groups), certifications, languages, **references**.
3. Correct what is wrong and press *Confirm & Continue*.
4. **Job match**: paste a real posting, press *Analyze Match*. Read the list "Skills the posting asks for that
   are not in your CV": tick **only** skills you really have; unticked ones must not be added. Check that the
   score is recalculated and the caption names what you confirmed.
5. **Results**: press *Optimize My CV*. In "Before and after" check that no number, date, employer or tool was
   added, that projects and leadership show their dates, and that a confirmed skill appears **only** in the
   skills list, not in a sentence. Note the "could not be rewritten safely" line, if any.
6. In *Review and edit* untick **Include references in the PDF**; in Results the PDF is marked out of date.
   Press *Prepare ATS PDF* twice, once with and once without the references; open both.
7. In the PDF check: one column, text you can select and search, no images, the summary as a list, the
   sections in order (education, experience, projects, leadership, skills, certifications, languages,
   references), every date and number of your CV, nothing cut at a page end, no heading alone at the bottom.
8. Paste the PDF text into an ATS check you trust (or copy it into a text file): the order must read like your CV.
9. *Sign out* and check that the page is empty again. *Delete My Account & Data* when you are done.

## Project structure

```
app/
  main.py            Application factory (create_app) and CORS setup
  api/
    router.py        Central api_router; register new route modules here
    routes/          One module per resource (health.py, auth.py, usage.py, users.py, cv.py, match.py)
    guards.py        What the model-calling endpoints share: one clean 503 for an AI failure, a deadline
    uploads.py       Reads one uploaded file into memory: after the user is known, in bounds, never on disk
    dependencies.py  get_current_user (put it on every protected route), service providers
  core/
    config.py        Pydantic Settings, validation, get_settings()
    exceptions.py    BaseAppException, ParsingError, ValidationAppError
    errors.py        Global FastAPI exception handlers (register_exception_handlers)
    logging_config.py  PII-free logging: redaction filter, configure_logging()
    request_id.py    Request id middleware (X-Request-ID)
    body_limit.py    The limit on the size of a request body, kept before the application reads any of it
    security.py      Password hashing (bcrypt) and access tokens (JWT): pure, no database or web framework
    llm/             ILLMProvider interface, LLMResult, LLM domain errors (no SDK code)
    pdf/             PdfTextExtractor interface and PDF domain errors (no PDF library code)
    cv/              CVParser / CVCorrector interfaces and CV errors (no LLM code)
    job_posting/     JobPostingParser interface and job posting errors (no LLM code)
    skills/          SkillNormalizer and normalizing-parser interfaces (no dictionary or LLM code)
    embeddings/      EmbeddingProvider interface (no SDK or numpy code)
    matching/        RequirementMatcher and RequirementJudge interfaces
    scoring/         ScoringEngine interface and scoring errors
    decision/        DecisionMaker interface and decision errors
    optimization/    CVGenerator, CVTailor, HallucinationGuard interfaces; optimization errors
    uplift/          OptimizationRunner interface
    cover_letter/    CoverLetterGenerator, CoverLetterWriter interfaces
    database.py      async engine, session factory and context manager, Base (the metadata)
    rendering/       CVRenderer interface, RenderingError
    phrasing.py      join_names / format_number for sentences in Turkish and English
    text.py          fold(): case, whitespace and Turkish i/ı insensitive comparison
    context.py       Per-request context (request id, set by the middleware)
  services/          Business logic (no dependency on the API layer)
    llm/             OpenAIProvider adapter, tenacity retry, build_llm_provider factory
    pdf/             PdfValidator, layout (columns), normalize, pdfplumber adapter, factory
    cv/              LLMCVParser, extraction prompt, CVCorrectionService, CVDocumentParser (PDF -> CV), JSON Pointer paths, factory
    job_posting/     LLMJobPostingParser, prompt, grounding check (anti-hallucination), factory
    skills/          HybridSkillNormalizer, synonyms.json dictionary, matching keys, pipeline, factory
    embeddings/      OpenAI embedding adapter, cache, EmbeddingService, cosine similarity, SemanticMatcher
    scoring/         scoring formula (with partial credit), experience estimate, rationale, ScoringService
    judge/           requirement judge (verified second look at open requirements), prompt, factory
    decision/        DecisionEngine (thresholds -> RED / YELLOW / GREEN), messages, factory
    optimization/    TailoringService (the loop), LLMCVGenerator, the prompt, rule checks (guards), merge, salvage (one sentence back to the original)
    hallucination/   HallucinationValidator, tool/term detection, the CV an answer claims, factory
    uplift/          OptimizationPipeline, UpliftService, keyword stuffing, skill surfacing, messages
    cover_letter/    CoverLetterService (the loop), prompt, rule checks, templates, generator, brief
    usage/           UsageService (the month, the quota: rules; the data is a repository's)
    accounts/        AccountService: erase the signed-in account (hard delete, all or nothing)
    retention/       RetentionService: delete usage logs past MAX_RETENTION_DAYS, in batches
    auth/            AuthService (accounts, login, password change, token -> user), build_auth_components
    match/           MatchAnalyzer, MatchOptimizer (the gate), gather_pair, build_match_* (one graph per request)
    rendering/       HarvardHtmlRenderer (Jinja2), the view of a CV, labels, date and link formatting,
                     the PDF converter (WeasyPrint)
  db/                models.py (users, api_keys, usage_logs), audit.py (zero data retention as code),
                     migrations.py (is the schema current?), repositories/ (BaseRepository and one per table),
                     dependencies.py (session and repository providers)
  schemas/           Pydantic data contracts (render.py, base.py, health.py, error.py, document.py, cv*.py, job_posting*.py, skill*.py, normalized.py, matching.py, scoring.py, decision.py, optimization.py, tailoring.py, uplift.py, cover_letter.py)
alembic.ini, migrations/   Alembic: env.py (async, URL from DATABASE_URL, privacy gate), versions/001_initial_schema.py
web/                 The Hirelign web app (PWA): index.html, css/, js/ (app, api, one file a page, i18n), sw.js, manifest, icons/, tests/ (node)
app/web.py           Serves site/ at / and web/ at /panel/ with the PWA headers
frontend/            The Streamlit page: app.py (entry), ui.py (layout), flow.py (session state and steps),
                     editor.py (the Review and edit tab), cv_edit.py (form <-> CV, validation, no Streamlit),
                     languages.py (CEFR levels and the CV's own way of writing a language),
                     client.py (the HTTP client, errors as messages), match.py (the analysis answer),
                     optimize.py (the optimization answer, the before/after comparison),
                     traffic.py (the bands), markdown.py (text shown as text), config.py (BACKEND_URL ...)
scripts/             Manual helpers (create_user.py (the first account), purge_retention.py (daily job), llm_smoke.py, try_cv.py, try_job.py, try_skills.py, calibrate_matching.py)
tests/               pytest suite (fakes.py, openai_mocks.py, pdf_factory.py, cv_samples.py, job_samples.py, json_schema_rules.py, speed.py (slow/fast files), changed.py (`pytest --changed`), live/)
  golden_set/        Ground-truth CV and job pairs (golden_set.json), schema, checks, evaluation harness
```

Dependency direction: `api -> services -> core`. Routers only translate HTTP to
service calls and contain no business logic.

## Adding a feature

1. Add schemas in `app/schemas/`.
2. Add logic in `app/services/`.
3. Add a route module in `app/api/routes/` and include it in `app/api/router.py`.
4. Add new settings as fields on `Settings` and as a line in `.env.example`
   (a test fails if they are out of sync).

## Job search ("Jobs that fit your CV")

`POST /api/v1/jobs/search` builds a query from the CV's job titles and technical skills only (names, e-mails, phone numbers and links are filtered out), asks one job source for current postings and returns title, company, link and a first compatibility score for each.

- `JOBS_SOURCE=web_search` (default): OpenAI Responses API `web_search` tool (`JOBS_WEB_SEARCH_MODEL`). A listing is kept only if its URL appears among the model's citations.
- Links are checked (https, public host; 404/410 are dropped; 403/429 are kept as "not checked"). The link is always shown; postings are never copied or stored.
- The score is a first estimate from the short text the source gave (`score_basis: "snippet"`). Paste the full posting in the match card for the real score. Usage is logged as `match_analyze`.
- Not legal advice: check each source's terms before a public launch.


The checklist to tick before setting `LLM_ZDR_CONFIRMED=true` is in `docs/zdr-onay-listesi.md`.
