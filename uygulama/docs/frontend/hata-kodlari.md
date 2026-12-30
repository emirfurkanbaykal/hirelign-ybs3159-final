# Hata kodları (API sözleşmesi)

Bu dosya koddan üretilir (`python -m scripts.export_api_contract`): elle düzenleme.

Her hata cevabı aynı gövdeyle gelir:

```json
{"error": "İnsanın okuyacağı açıklama", "code": "makinenin_okuyacagi_kod", "request_id": "..."}
```

Arayüz **`code`** alanına göre karar verir, `error` metnine göre değil (metin değişebilir, kod
değişmez). `request_id`'yi kullanıcıya "destek kodu" olarak gösterebilirsin; başka bir şey
gösterme (yığın izi, sunucu adı vb. zaten gönderilmez).

| Kod | HTTP | Ne zaman |
|-----|------|----------|
| `alert_hours_limit` | 422 | The chosen hours are more than the plan allows. |
| `alert_limit_reached` | 429 | The plan allows no further search of the alert yet (the next one is at ``next_run_at``). |
| `alert_needs_email` | 422 | An alert tells its findings by e-mail only: it needs the person's address and consent. |
| `alert_not_found` | 404 | The account has no job alert. |
| `bad_upload` | 400 | The upload is not what the endpoint takes: malformed, no file, several files, an extra field. |
| `consent_required` | 403 | The user has not accepted the privacy policy that is in force (or any at all). |
| `contact_unavailable` | 503 | The contact form cannot be delivered now (the CRM is off or unreachable): try later. |
| `current_password_incorrect` | 403 | A password change was asked for with a wrong current password (the token itself is fine). |
| `cv_correction_error` | 422 | A batch of corrections could not be applied. Nothing was changed. |
| `cv_extraction_failed` | 502 | The model kept returning unusable answers, even after retrying with feedback. |
| `cv_not_a_cv` | 422 | The text is not a CV (for example a recipe or a blank page): nothing was extracted. |
| `cv_parse_error` | 422 | Base class: the CV text could not be turned into structured data. |
| `cv_text_too_long` | 413 | The text exceeds the configured length limit (checked before any LLM call). |
| `cv_text_too_short` | 422 | The text is empty or too short to be a CV (checked before any LLM call). |
| `database_conflict` | 409 | The change breaks a rule of the database (a duplicate, a missing parent, a check). |
| `database_error` | 500 | A database operation failed and was rolled back. |
| `database_unavailable` | 503 | The database cannot be reached (the message never holds the connection URL). |
| `decision_error` | 422 | Base class: no decision could be made. |
| `decision_invalid_score` | 422 | The score is not a whole number (or not a scoring result at all). |
| `email_not_verified` | 403 | The password is right, but the address was never proved (the link in the e-mail). |
| `google_sign_in_failed` | 401 | Google's answer could not be trusted (the token is not genuine, expired or unverified). |
| `hallucination_detected` | 502 | The optimized CV states something the original CV does not. |
| `interview_category_not_found` | 404 | There is no interview question category with that name. |
| `invalid_credentials` | 401 | The user name or the password is wrong (the same answer whichever of them it is). |
| `invalid_link` | 400 | The link of an e-mail is forged, expired, or already used. |
| `job_posting_extraction_failed` | 502 | The model kept returning unusable answers, even after retrying with feedback. |
| `job_posting_no_requirements` | 422 | The text is a job posting, but it states no requirement the candidate can be matched on. |
| `job_posting_not_a_job_posting` | 422 | The text is not a job posting (a recipe, a CV, a blank page, ...): nothing was extracted. |
| `job_posting_parse_error` | 422 | Base class: the job posting text could not be turned into structured requirements. |
| `job_posting_text_too_long` | 413 | The text exceeds the configured length limit (checked before any LLM call). |
| `job_posting_text_too_short` | 422 | The text is empty or too short to be a job posting (checked before any LLM call). |
| `job_search_error` | 500 | Base class of the errors of the job search. |
| `job_search_no_keywords` | 422 | The CV has neither a job title nor a skill to search with. |
| `job_source_not_configured` | 500 | The chosen source needs a key that this installation does not have (a fault to fix). |
| `job_source_unavailable` | 503 | The source did not answer, or answered in a way that cannot be used. Try again later. |
| `llm_configuration_error` | 500 | Missing/invalid credentials, unknown model, quota problem, rejected request. |
| `llm_error` | 502 | Base class for every LLM-related error. |
| `llm_parsing_error` | 502 | The model answered, but the answer is unusable. |
| `llm_rate_limited` | 503 | The provider kept answering with rate limits (HTTP 429) after all retries. |
| `llm_timeout` | 504 | The provider kept timing out after all retries. |
| `llm_unavailable` | 503 | The provider could not be used after all retries (connection, server, overload). |
| `mail_not_configured` | 503 | This installation cannot send e-mail (a fault to fix: the alert would never reach anyone). |
| `not_authenticated` | 401 | The request carries no valid proof of who is asking. |
| `not_found` | 404 | A record that was asked for does not exist (nothing about the record in the message). |
| `optimization_error` | 500 | Base class: the CV could not be tailored to the job posting. |
| `optimization_rule_violation` | 502 | The model's answer breaks a rule of the optimization prompt (structure, tone, numbers...). |
| `parsing_error` | 422 | Input (for example an uploaded CV) could not be parsed into structured data. |
| `payload_too_large` | 413 | The request body is larger than this installation accepts (``MAX_REQUEST_BODY_KB``). |
| `pdf_corrupt` | 422 | The PDF is damaged or malformed and cannot be read. |
| `pdf_encrypted` | 422 | The PDF is encrypted or password-protected. No password is ever guessed or bypassed. |
| `pdf_engine_unavailable` | 503 | The PDF engine (WeasyPrint and the system libraries it needs) cannot be loaded. |
| `pdf_error` | 422 | Base class for every PDF reading error. |
| `pdf_scanned` | 422 | The PDF has (almost) no selectable text: it is scanned, image-only or unreadable. |
| `pdf_too_large` | 413 | The file is larger than the configured size limit. |
| `pdf_too_many_pages` | 413 | The document has more pages than the configured limit. |
| `pdf_unsupported_type` | 415 | The uploaded content is not a PDF (checked by content, not by file extension). |
| `policy_version_mismatch` | 409 | The version of the policy the client says it shows is not the one in force. |
| `posting_missing` | 409 | The saved posting was kept without its requirements: it has to be analyzed first. |
| `quota_exceeded` | 429 | The month's token quota is used up: no model is asked until the next month. |
| `rate_limited` | 429 | Too many requests in a short time: ``Retry-After`` says how many seconds to wait. |
| `registration_disabled` | 403 | New accounts cannot be opened through the API on this installation. |
| `rendering_error` | 500 | The CV could not be turned into a document (a template or a style sheet is broken). |
| `saved_cv_not_found` | 404 | The account has no saved CV. |
| `saved_job_not_found` | 404 | The account has no saved posting with this id. |
| `scoring_error` | 422 | Base class: the CV could not be scored against the posting. |
| `scoring_no_requirements` | 422 | The posting lists no mandatory or preferred skill, so there is nothing to compare. |
| `signup_closed` | 403 | Opening an account with an e-mail address or Google is not set up on this installation. |
| `too_many_attempts` | 429 | Too many tries in a short time: wait and try again. |
| `unsupported_media_type` | 415 | The request is not in a form the endpoint reads (it is not ``multipart/form-data``). |
| `username_taken` | 409 | The user name is already in use. |
| `validation_error` | 422 | Data is well-formed but violates a business rule or schema constraint. |
| `vault_error` | 500 | Base class of the errors of the vault. |
| `vault_not_configured` | 503 | This installation has no (valid) vault key: nothing can be saved or read (a fault to fix). |
| `vault_unreadable` | 500 | A saved item cannot be opened (the key changed, or the record is damaged). |
