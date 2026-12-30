# API referansı (arayüz için)

Taban adres: arayüz FastAPI ile aynı origin'den sunuluyorsa boş bırakın (`""`). Ayrı bir
geliştirme sunucusundaysanız `http://localhost:8000` kullanın. Tüm gövdeler JSON'dır (aksi
yazıyorsa belirtilmiştir). Kesin şema `openapi.json` içinde, gerçek cevap örnekleri
`ornekler/` klasöründe.

**Kimlik doğrulama:** girişten dönen `access_token` her istekte
`Authorization: Bearer <token>` başlığıyla gönderilir. Token'ı `sessionStorage`'da tutun.
`401` gelirse token'ı silin ve giriş ekranına dönün.

**Hata gövdesi** her zaman aynıdır: `{"error": "...", "code": "...", "request_id": "..."}`.
Karar `code` alanına göre verilir (`hata-kodlari.md`).

"Açık" uç noktalar token istemez. "Rıza" yazanlar ayrıca kabul edilmiş gizlilik politikası
ister; yoksa `403 consent_required` döner.

## Herkese açık

| Yöntem | Yol | Ne için | Örnek |
|--------|-----|---------|-------|
| GET | `/health` | Sunucu ayakta mı | `{"status":"ok","version":"..."}` |
| GET | `/health/ready` | Veritabanı ve göçler hazır mı (değilse 503) | |
| GET | `/api/v1/legal` | Aydınlatma metni bilgileri: veri sorumlusu, iletişim, politika sürümü, kimlere aktarılıyor | `ornekler/legal.json` |
| GET | `/api/v1/auth/config` | Giriş ekranında e-postayla kayıt ve Google seçenekleri açık mı | `ornekler/auth-config.json` |

## Hesap ve giriş

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| POST | `/api/v1/auth/login` | açık | **form** (`application/x-www-form-urlencoded`): `username` (e-posta veya kullanıcı adı), `password` → `{access_token, token_type, expires_in}` (`ornekler/login.json`). Yanlış bilgi: `401 invalid_credentials`. Doğrulanmamış e-posta: `403 email_not_verified`. Çok deneme: `429 too_many_attempts`. |
| POST | `/api/v1/auth/signup` | açık | `{email, password}` → `202 {"status":"check_your_mail"}`. Adres kayıtlı olsa da olmasa da aynı cevap döner (hesap avcılığını önler). Doğrulama bağlantısı e-postayla gelir. |
| GET | `/api/v1/auth/verify?token=` | açık | E-postadaki bağlantı; HTML sayfa döner (arayüz çağırmaz). |
| POST | `/api/v1/auth/resend` | açık | `{email}` → 202 (her durumda aynı cevap) |
| POST | `/api/v1/auth/forgot` | açık | `{email}` → 202 (her durumda aynı cevap). E-postadaki bağlantı arayüze `/?reset=<token>` olarak gelir. |
| POST | `/api/v1/auth/reset` | açık | `{token, new_password}` → token (doğrudan giriş yapılmış olur). Bağlantı tek kullanımlıktır ve 1 saat geçerlidir; değilse `400 invalid_link`. |
| POST | `/api/v1/auth/google` | açık | `{credential}` (Google'ın verdiği ID token) → token |
| POST | `/api/v1/auth/register` | açık | Eski kullanıcı adıyla kayıt; çoğu kurulumda kapalıdır (`registration_disabled`). Yeni arayüz `signup` kullanır. |
| POST | `/api/v1/auth/refresh` | token | Gövde yok → yeni token. Oturumu kullanıcı çalışırken uzatır. Token bitmeden yaklaşık 5 dakika önce, kullanıcı son 10 dakikada bir şey yaptıysa çağırın (`web/js/session.js`). Oturum girişten en fazla `AUTH_SESSION_MAX_HOURS` (12) saat sonra biter; şifre değişince eski oturumlar düşer. |
| GET | `/api/v1/auth/me` | token | `{id, username, plan, monthly_token_quota, consent_..., consent_required}` (`ornekler/me.json`) |
| POST | `/api/v1/auth/password` | token | `{current_password, new_password}` → yeni token |

Şifre kuralı: en az 12 karakter; kullanıcı adını içeremez. Kural sunucuda da
denetlenir; ihlalde `422` döner ve okunur bir mesaj gelir.

## Rıza (KVKK)

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| GET | `/api/v1/consent/me` | token | `{active_policy_version, accepted_policy_version, accepted_at, consent_required, marketing_opt_in, marketing_changed_at}` |
| PUT | `/api/v1/consent/me` | token | `{policy_version, explicit_consent: true, abroad_transfer: true, marketing_opt_in: false}`: iki kutu zorunludur (eksik ya da `false` ise 422). `policy_version`, `active_policy_version` ile aynı olmalıdır; değilse `409 policy_version_mismatch` döner (bu durumda rıza ekranını yeniden gösterin). |
| PUT | `/api/v1/consent/me/marketing` | token | `{allow: bool}`: pazarlama izni tek başına değişir, açık rıza dokunulmaz. |
| DELETE | `/api/v1/consent/me` | token | Açık rızayı geri alır: kasadan `profile`, `jobs`, `alert` silinir; `contact` ve pazarlama izni kalır. |

Girişten sonra ilk iş `GET /consent/me` çağrısıdır. `consent_required: true` ise rıza ekranı
gösterilir. Örnekler: `consent-once.json`, `consent-sonra.json`, `hata-403-riza-yok.json`.

## CV

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| POST | `/api/v1/cv/parse` | rıza | **multipart**: `file` (PDF, en fazla 10 MB) → `CV` (`ornekler/cv-parse.json`). 10-60 sn sürebilir. Hatalar: `pdf_scanned` (taranmış görüntü), `pdf_encrypted`, `pdf_too_large`, `cv_not_a_cv`... |
| POST | `/api/v1/cv/render` | rıza | `{cv, language: "tr"\|"en", include_references: bool}` → `application/pdf` (ikili veri; blob olarak indirin) |

`CV` nesnesi istemcide düzenlenir ve sonraki her istekte olduğu gibi gönderilir. Alanlar:
`contact`, `summary`, `education[]`, `work_experience[]`, `projects[]`, `certifications[]`,
`languages[]`, `leadership[]`, `references[]`, `skills{technical_skills, soft_skills,
user_attested, user_attested_languages, groups}`. Tarih biçimi `YYYY-MM`, `YYYY` veya
`Present`. Düzenleme kuralları ve doğrulama için `web/js/cvedit.js` dosyasına bakın.

## Eşleşme (trafik ışığı)

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| POST | `/api/v1/match/analyze` | rıza | `{cv, job_text, language}` → `{job, scoring, decision, optimization_allowed}` |
| POST | `/api/v1/match/analyze-mine` | rıza | `{job_text, source_domain, language}` → sözleşme sürüm 2: `{schema_version: 2, score, band, requirements[], experience, posting, cache_hit}`. CV, hesapta kayıtlı tam CV'den okunur. Dakikada 6, saatte 60 istek (`429 rate_limited` + `Retry-After`); aylık jeton bitince `429 quota_exceeded`; kayıtlı CV yoksa `404 saved_cv_not_found`. |
| POST | `/api/v1/match/optimize` | rıza | `{cv, job, company_name?, language}` (`job` alanına analiz cevabındaki `job` nesnesini olduğu gibi koyun) → `{decision, outcome{cv, tailoring, baseline, uplift, cover_letter}}`. Her bantta çalışır; eksik beceri CV'ye eklenmez. |
| POST | `/api/v1/match/optimize-saved` | rıza | `{job_id, language}` → `optimize` ile aynı cevap. CV ve ilan hesaptaki kayıtlardan okunur: `404 saved_cv_not_found`, `404 saved_job_not_found`, `409 posting_missing`. |

`analyze` cevabı (`ornekler/analyze-yesil.json`, `-sari`, `-kirmizi`):

- `decision.score` (0-100), `decision.color_code` (`RED` / `YELLOW` / `GREEN`),
  `decision.status` (`LOCKED` / `WARNING_ACTIVE` / `APPROVED`).
- `decision.user_message`: kullanıcıya **olduğu gibi** gösterilecek metin.
- `decision.borderline`: `"up"`, `"down"` veya `null`. Skor bir sınıra 2 puan veya daha yakınsa
  dolar; sonuç kesin değildir.
- `optimization_allowed`: her zaman `true` (eski istemciler için duruyor). Bantlar: 0-64
  kırmızı, 65-79 sarı, 80-100 yeşil.
- `scoring.breakdown`: `mandatory_met/total`, `preferred_met/total`, `experience{required_years,
  found_years, verified, multiplier}`, `gaps[]` (`requirement`, `kind`: mandatory/preferred,
  `closest`, `similarity`), `ceiling_applied` (eksik kritik beceri skoru 79'da tuttu),
  `cap_applied` (hiçbir zorunlu beceri yok, skor en fazla 20).
- `scoring.missing_critical_skills`, `scoring.improvable_points`, `scoring.rationale`.
- `job`: ilanın okunmuş hâli (`job_title`, `mandatory_skills`, `preferred_skills`,
  `minimum_years_of_experience`, `language_requirements`, `other_requirements`,
  `skill_alternatives`, `field_of_study`).
  - `skill_alternatives`: `[{options: ["Python","Java"], open_ended: true}]` — "Python, Java vb."
    gibi seçenekli beceriler. Her grup **tek şart** sayılır, biri yeter. `open_ended` ise
    benzeri bir beceri de kabul edilir. Ekranda "Seçenekli yetenekler: Python / Java veya
    benzeri" diye gösterin (`ornekler/analyze-secenekli.json`).
  - `field_of_study`: `{fields: ["Bilgisayar Mühendisliği"], related_accepted: true, required:
    true}` — bölüm şartı. Skora bir şart olarak girer; `related_accepted` ise ilgili bölümler de
    kabul edilir.
- `scoring.breakdown.gaps[].type`: `skill`, `language`, `options` (bir seçenek grubu) veya
  `field_of_study` (bölüm). **"Bu beceriye sahibim" kutusu yalnızca `skill` için gösterilir**;
  bir bölüm veya grup "işaretlenerek" CV'ye eklenmez.

`optimize` cevabı (`ornekler/optimize.json`):

- `outcome.tailoring.status`: `optimized` (değiştirildi), `unchanged` (değiştirmeye gerek
  yoktu) veya `fallback` (güvenli değildi, orijinal korundu; `warning` alanını gösterin).
  `fallback_where` alanı orijinale dönen yerleri listeler.
- `outcome.uplift`: `original_score`, `optimized_score`, `delta`, `message`,
  `surfaced_skills` (deneyimde zaten olan, şimdi beceri listesine de eklenenler),
  `stuffing.detected` (anahtar kelime doldurma uyarısı).
- `outcome.cover_letter`: `status`, `letter.content` (düz metin), `warning`.
- `outcome.cv`: uyarlanmış CV. PDF için `/cv/render` çağrısına bu nesne gönderilir.

Eksik beceri onayı istemcide yapılır: kullanıcının işaretlediği beceriler
`skills.technical_skills` ve `skills.user_attested` alanlarına eklenir, sonra `analyze` yeniden
çağrılır (`web/js/flow.js` → `missingSkills`, `confirmSkills`, `missingLanguages`,
`confirmLanguages`).

## İş ilanı bulma

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| POST | `/api/v1/jobs/search` | rıza | `{cv, location?, focus?, limit: 1-15 (varsayılan 15), language, work_mode, level, posted_within_days}` → `{keywords, location, source, listings[{title, company, url, snippet, published, place, work_mode, source, link_status, compatibility_label, compatibility_level, score_available, manual_extension_required, score, color_code, score_basis, top_gaps}], dropped, unscored}` |

**İlan keşfi (web arama).** Bu uç nokta bir *keşif katmanıdır*: en fazla 15 ilan döner ve ilan başına
model çağrısı yoktur (ilan ayrıştırma, embedding, hakem çalışmaz). Her ilanda sayı yerine 3 kademeli
uyumluluk etiketi vardır; `score`, `color_code`, `score_basis` bu uçta her zaman `null` ve `top_gaps`
boştur (alanlar şemada kalır, uyarı hattı kullanır).

| `compatibility_label` | `compatibility_level` | Anlamı |
|---|---|---|
| `"Çok Uyumlu"` | `high` | Başlık ve beceriler CV ile büyük ölçüde örtüşüyor |
| `"Orta Uyumlu"` | `medium` | Kısmen örtüşüyor |
| `"Az Uyumlu"` | `low` | Az örtüşüyor |
| `"Düşük İlgi"` | `low` | Karşılaştıracak yeterli bilgi yok (en kötü durum; asla "puanlanamadı" yazılmaz) |

Etiket yalnızca ilk bakıştır. Kesin sayısal skor ve trafik ışığı (`APPROVED` / `WARNING_ACTIVE` /
`LOCKED`) ilan seçilip "Analiz et" denince (`POST /api/v1/match/analyze`) ya da tarayıcı
eklentisiyle ilan metni aktarılınca çalışmaya devam eder.

**Bütün siteler** aynı havuzda ve aynı etiketle gösterilir. LinkedIn'in herkese açık araması doğrudan da
sorulur (`source: "linkedin"`). Kariyer.net ve Indeed bağlantı denetimini reddettiği için ilanları
`link_status: "unknown"` gelir; dolu havuzda Kariyer.net'e en çok 3 yer ayrılır. Beşten az ilan kalırsa
arama LinkedIn'de bir kez genişletilir (90 güne kadar eski ilanlar, bütün seviyeler, aynı şehir).

Filtreler (İşler sayfası): `work_mode` = `any` / `remote` / `hybrid` / `onsite`; `level` =
`any` / `intern` / `new_grad` / `junior` / `mid` / `senior`; `posted_within_days` = 1, 3, 7, 14, 30
(varsayılan), 60 veya 90. Gizlenen ilanlar aramada bir daha gelmez.

### Beğendiklerim / Başvurduklarım / Gizlenenler

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| GET | `/api/v1/vault/jobs` | rıza | `{jobs[{id, url, source, title, company, place, score, color_code, status, analysis?, saved_at, applied_at}], counts{liked, applied, hidden}}`, en yeni önce |
| PUT | `/api/v1/vault/jobs` | rıza | `{url (https), title, company?, place?, score?, color_code?, status?: liked / applied / hidden (yoksa eski etiket, yeni kayıtta liked), analysis?: {analysis_version: 1, score, requirements[], experience}}` → aynı liste. `analysis` varsa skor ve renk ondan gelir; sunucu `analyzed_at` yazar, izleme parametrelerini atar. Aynı adrese yeni işaret eskisinin yerini alır; `applied_at` bir kez konunca kalır. |
| DELETE | `/api/v1/vault/jobs/{job_id}` | rıza | Kimlikle (16 hex) çıkar → aynı liste; bilinmeyen kimlik listeyi değiştirmez |
| DELETE | `/api/v1/users/me/saved-jobs` | token | 204, hepsini siler (rıza gerekmez) |

Yalnızca kart saklanır (ilan metni değil), şifreli; en fazla 300 kayıt, fazlasında önce en eski
gizlenenler gider. Kasa anahtarı yoksa `503 vault_not_configured`.

Arama için yalnızca unvan, beceri ve şehir gönderilir; ad veya iletişim bilgisi gitmez. Bu uç
nokta demo modunda kapalıdır (`job_source_not_configured`). Gerçek modelde OpenAI web araması
kullanır. Etiket ön tahmindir; kesin skor için ilan metniyle `analyze` çağrılır.

## Kayıtlı CV ve iş uyarısı (isteğe bağlı özellikler)

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| GET | `/api/v1/vault/cv/status` | rıza | `{saved, updated_at}` |
| PUT | `/api/v1/vault/cv` | rıza | `CV` → `{saved: true, updated_at}`. Şifreli saklanır; yalnızca kullanıcı isterse. |
| GET | `/api/v1/vault/cv` | rıza | Kayıtlı `CV`, yoksa `404 saved_cv_not_found` |
| DELETE | `/api/v1/users/me/saved-cv` | token | 204 (rıza gerekmez: geri almak her zaman mümkün) |
| GET | `/api/v1/vault/alert` | rıza | `AlertView`, yoksa `404 alert_not_found` |
| PUT | `/api/v1/vault/alert` | rıza | `{focus?, location?, min_score, enabled, email_consent, hours}` → `AlertView`. `hours`: arama saatleri, 0-23, **Türkiye saati**, en çok ücretsiz planda 3, ücretlide 5 (`422 alert_hours_limit`); boşsa 03:00. Açık bir uyarı için `email_consent: true` zorunludur (`422 alert_needs_email`). |
| POST | `/api/v1/vault/alert/run` | rıza | Kayıtlı uyarıyı şimdi ara → `AlertView` (arayüz kullanmaz: anlık arama için `POST /api/v1/jobs/search`). Seçilen saatlerden **ayrı, ekstra** bir haktır: son 24 saatte ücretsiz planda 3, ücretlide 5 (`429 alert_limit_reached`); aylık kotadan da düşer (`429 quota_exceeded`). `AlertView.manual_left` kalan hakkı, `hours_limit` seçilebilecek saat sayısını söyler. |
| POST | `/api/v1/vault/alert/seen` | rıza | Yenileri görüldü olarak işaretle |
| DELETE | `/api/v1/users/me/alert` | token | 204 |

`AlertView`: `settings`, `matches[{title, company, url, score, color_code, found_at, new,
mailed}]`, `last_run_at`, `last_status` (`ok` / `no_cv` / `error` / `mail_failed`),
`last_sent`, `next_run_at`, `new_count`. **`mailed: true` olan eşleşmeler arayüzde
listelenmez** (bunlar e-postayla gönderilmiştir). E-posta sunucusu yoksa
`503 mail_not_configured` döner; kasa anahtarı yoksa `503 vault_not_configured` döner ve bu
özellik kartı gizlenir.

| GET | `/api/v1/unsubscribe?token=` | açık | E-postadaki "abonelikten çık" bağlantısı; HTML döner. Arayüz çağırmaz. |
|-----|-----|-----|-----|

## Mülakat çalışma sayfası

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| GET | `/api/v1/interview/pool` | rıza | → `{categories[{id, title, description, basis, aliases[], count}], notice}`. Model yok, ücret yok. |
| GET | `/api/v1/interview/pool/{category}` | rıza | → `{category, questions[{id, category, level, kind, question, points[], source}], sponsor?{label, title, provider, description, url}}`. Bilinmeyen kategori `404 interview_category_not_found`. |
| POST | `/api/v1/interview/more` | rıza | `{category, level?: junior/mid/senior, count: 1-5, exclude?: [ekrandaki sorular, en fazla 30], language}` → `{questions[...], stored: false}` (`source: "ai"`) |
| POST | `/api/v1/interview/feedback` | rıza | `{question, category, answer (en fazla 3000 karakter), points?: [en fazla 6], language}` → `{points[{point, covered, note}], covered_count, strengths, improvements, overall: 1-5, outline, word_count, length_hint: short/ok/long, stored: false}` |

Kategoriler: `python`, `sql`, `aws`, `kubernetes`, `data`, `excel`, `figma`, `git` (her birinde 10 soru).
`level`: `junior`, `mid`, `senior`. `kind`: `concept`, `practical`, `scenario`. **Sorular elle yazılmıştır ve
gerçek şirket mülakat soruları değildir**; `notice` metnini sayfada gösterin, `basis` alanını "Dayanak" olarak
yazın. `points` bir kontrol listesidir ("iyi bir cevapta olması gerekenler"): kullanıcı cevap yazmadan açılmasın,
"İpuçlarını göster" düğmesiyle açılsın. `source: "ai"` olan sorular ve ipuçları bir insan tarafından
kontrol edilmemiştir: "Yapay zekâ yazdı" etiketi ve uyarı notu gösterilmelidir. `more` isteğinde CV yoktur;
yalnızca kategori, seviye ve ekrandaki soruların metni gider. `feedback` isteğinde `points` olarak sorunun kendi
`points` listesini gönderin; cevapta her biri için `covered` döner. Soru yazılırken veya geri bildirimde yaş, medeni
durum, çocuk, din, sağlık ve askerlik gibi konulara girilmez. `outline` yalnızca cevaptaki bilgileri kullanır,
eksik bilgiler `[köşeli parantez]` içinde yer tutucu olarak gelir.
**Cevaplar hiçbir yerde saklanmaz ve loglanmaz.** Bu yüzden arayüz de cevapları `localStorage`'a
yazmamalıdır. `more` ve `feedback` çağrıları kullanım kaydına `interview_questions` / `interview_feedback`
olarak geçer.

**Analizden kısayol:** `aliases` listeleri (küçük harf) bir becerinin adını bir kategoriye bağlar. Analiz
sonucundaki eksiklerden (`gaps[].requirement`, `type` değeri `skill`, `options` veya `language`) hangisinin
adı bir `aliases` öğesini tam sözcük olarak içeriyorsa "Python mülakatı →" gibi bir kısayol gösterin. Eşleştirme
tamamen istemcidedir, sunucuya hiçbir şey gönderilmez. Metinleri karşılaştırmadan önce küçük harfe çevirin,
aksanları ve Türkçe noktasız `ı` harfini kaldırın (`VERİ` ile `veri` aynıdır) ve sözcük sınırı gözetin
(`ui` kelimesi `build` içinde sayılmaz).

**Sponsorlu kart:** `sponsor` boş değilse kartı her zaman `label` ("Sponsorlu") etiketiyle gösterin. Bağlantı
yalnızca `https` olmalıdır ve `target="_blank" rel="sponsored noopener noreferrer nofollow"` ile açılır. Kart
kategoriye aittir, kişiye değil: bağlantıya kullanıcıya ait hiçbir değer eklemeyin. Kart sorulardan ayrı
durur ve soruların sırasını değiştirmez.

## Gizlilik ve hesap

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| GET | `/api/v1/users/me` | token | Profil sayfası: `{id, username, email, plan, created_at, identity_verified_at, password_changed_at, consent_policy_version, consent_timestamp, has_password, email_readable}`. `has_password: false` ise hesap Google ile giriyordur, şifre değiştirme formunu göstermeyin. Rıza gerektirmez. |
| GET | `/api/v1/users/me/export` | token | Hesapla ilgili tutulan her şey (JSON). Dosya olarak indirin: `hirelign-verilerim.json`. (`ornekler/export.json`) |
| PUT | `/api/v1/users/me/career` | token | Kariyer durumu beyanı: `{"status": …}`; değerler `seeking`, `applied`, `interviewing`, `hired`, `paused` ya da `null`. Rıza gerekmez; değer loglanmaz. Yanıt `{status, changed_at}`. |
| PUT | `/api/v1/users/me/onboarding` | token | Tanıtım bitti → `{done_at}`. İlk tarih korunur. Profildeki alan: `onboarding_done_at`. |
| DELETE | `/api/v1/users/me` | token | 204. Hesap, kayıtlı CV, uyarı ve kullanım kayıtları kalıcı olarak silinir. Sonra token'ı silin. |
| GET | `/api/v1/usage/me` | token | Bu ayki kullanım: token sayıları ve kota (`ornekler/usage.json`) |

## Zaman aşımları ve tekrar

- `cv/parse` için 300 sn, `analyze`, `optimize` ve `jobs/search` için 200 sn, diğerleri için
  30 sn.
- `429` gelirse kullanıcıya "biraz sonra tekrar dene" gösterin; otomatik yeniden deneme
  yapmayın.
- `502`, `503` veya `504` gelirse "servis geçici olarak yanıt vermiyor" gösterin ve
  `request_id` değerini destek kodu olarak verin.

## Tanıtım sitesi

| Yöntem | Yol | Erişim | Gövde → Cevap |
|--------|-----|--------|---------------|
| POST | `/api/v1/site/contact` | herkese açık | `{name, email, title, body, privacy: true, allow: false}` → `201 {receipt}`. Mesaj CRM'e iletilir, motorda saklanmaz. `422`, `429 rate_limited` (dakikada 5), CRM'e ulaşılamazsa `503 contact_unavailable`. |
