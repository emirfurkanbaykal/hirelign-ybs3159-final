# Hirelign: uçtan uca mimari, iş akışı ve darboğaz analizi

Bu belge kod tabanından (`app/`, `web/`, `migrations/`) çıkarıldı. Süreler, 15 Aralık 2026'da yerel
sunucuda (`uvicorn`, SQLite, `gpt-4o-mini` + `gpt-4.1` web araması) alınan gerçek kayıtlardan okundu.
Bunlar tek kullanıcılı ölçümler, yük testi sonucu değil.

---

## 1. Bileşenler

| Katman | Nerede | Ne yapar |
|---|---|---|
| Arayüz | `web/` (vanilla JS SPA, service worker) | Giriş, onay, 3 adımlı akış (CV → ilan eşleşmesi → iş bulma), mülakat sayfası. FastAPI aynı porttan sunar (`mount_web`). |
| API | `app/api/routes/*` (FastAPI) | `auth`, `consent`, `cv`, `match`, `jobs`, `vault`, `interview`, `usage`, `users`, `legal`, `health`, `unsubscribe` |
| Ara katmanlar | `app/main.py` | `RequestIdMiddleware` → `CORSMiddleware` → `BodyLimitMiddleware`; hata yakalayıcılar |
| Kimlik ve izin | `services/auth`, `services/identity`, `core/ratelimit.py` | E-posta/şifre + Google, JWT, giriş/kayıt hız sınırı (bellekte), KVKK onay kapısı (`get_consented_user`) |
| Alan servisleri | `services/cv`, `job_posting`, `skills`, `embeddings`, `judge`, `scoring`, `decision`, `match`, `optimization`, `hallucination`, `rendering`, `jobs`, `interview` | CV okuma, ilan okuma, beceri normalleştirme, anlamsal eşleşme, puan, trafik ışığı, CV uyarlama, PDF |
| Kasa | `services/vault`, `core/vault` | Kayıtlı CV, beğenilen ilanlar, ilan uyarısı; Fernet ile mühürlü (`VAULT_KEY`) |
| Zamanlayıcı | `services/alerts/scheduler.py` | İlan uyarısı döngüsü; web süreci içinde `asyncio` görevi |
| Veritabanı | `core/database.py`, `migrations/` | SQLAlchemy 2 async; SQLite (geliştirme) veya PostgreSQL. Tablolar: `users`, `api_keys`, `usage_logs`, `vault_items` (başkası yazılamaz, `db/audit.py`) |
| Dış bağımlılıklar | | OpenAI (Responses API: yapılandırılmış çıktı + web araması; embeddings), SMTP, Google kimlik doğrulama, ilan sayfaları (link kontrolü) |

```mermaid
flowchart TD
    U["Kullanıcı (tarayıcı)"] --> WEB["web/ SPA + service worker"]
    WEB -->|"HTTPS /api/v1"| MW["Ara katmanlar: request id, CORS, gövde sınırı"]
    MW --> AUTH["Kimlik: JWT, Google, hız sınırı"]
    AUTH --> CONSENT{"KVKK onayı var mı?"}
    CONSENT -->|hayır| C403["403 onay gerekli"]
    CONSENT -->|evet| ROUTES["Rotalar: cv, match, jobs, vault, interview"]

    ROUTES --> CVS["CV servisi: pdfplumber + LLM ayrıştırma"]
    ROUTES --> MATCH["Eşleşme: ilan okuma, beceri normalleştirme, embeddings, hakem, puan, karar"]
    ROUTES --> OPT["Uyarlama: üretici, korumalar, uydurma kontrolü"]
    ROUTES --> REND["PDF: Harvard şablonu, WeasyPrint (iş parçacığı)"]
    ROUTES --> JOBS["İş arama: web araması, yer/tarih filtresi, link kontrolü, puanlama"]
    ROUTES --> VAULT["Kasa: Fernet ile mühürlü kayıtlar"]
    ROUTES --> INT["Mülakat: özgün soru havuzu, AI ek soru ve geri bildirim"]
    ROUTES --> USAGE["Kullanım: aylık token kotası"]

    CVS --> OAI[("OpenAI LLM")]
    MATCH --> OAI
    MATCH --> EMB[("OpenAI embeddings")]
    OPT --> OAI
    INT --> OAI
    JOBS --> WS[("OpenAI web araması")]
    JOBS --> SITES[("Şirket ilan sayfaları, iş ilanı siteleri hariç")]
    JOBS --> MATCH

    VAULT --> DB[("SQLite / PostgreSQL")]
    USAGE --> DB
    AUTH --> DB

    SCHED["Zamanlayıcı: asyncio döngüsü, web süreci içinde"] --> DB
    SCHED --> JOBS
    SCHED --> SMTP[("SMTP e-posta")]
```

---

## 2. Uçtan uca iş akışı

### 2.1 Adımlar (girdi → işleme → çıktı)

1. **Giriş ve onay.** Kullanıcı kayıt olur (e-posta doğrulama linki) ya da Google ile girer. JWT alınır. Aydınlatma metni ve açık rıza (`PUT /consent`) olmadan veri işleyen rotalar 403 döner.
2. **CV yükleme (`POST /cv/parse`).** PDF boyut ve tür kontrolünden geçer, `pdfplumber` ile iş parçacığında metne çevrilir, LLM yapılandırılmış çıktı ile `CV` şemasına dönüştürür. Bozuk cevapta gerekçeyle tekrar denenir. CV saklanmaz, sadece cevapta döner.
3. **CV düzenleme ve isteğe bağlı saklama (`PUT /vault/cv`).** Kullanıcı ekranda düzeltir. İsterse Fernet ile mühürlenip `vault_items` tablosuna yazılır.
4. **İlan eşleşmesi (`POST /match/analyze`).** İlan metni LLM ile okunur. Bu sırada CV becerileri paralel olarak normalleştirilir (sözlük, sonra LLM). İlan becerileri normalleştirilir, embeddings ile anlamsal eşleşme yapılır, belirsiz kalanlar tek bir LLM "hakem" çağrısına gider. Puan saf formülle hesaplanır, karar motoru trafik ışığını verir (APPROVED, WARNING_ACTIVE, LOCKED).
5. **CV uyarlama (`POST /match/optimize`).** Sadece karar izin veriyorsa çalışır. Üretici LLM CV'yi ilana göre yeniden yazar, korumalar ve uydurma kontrolü cevabı denetler, reddedilirse geri bildirimle yeniden dener, olmazsa güvenli geri dönüş uygulanır.
6. **PDF (`POST /cv/render`).** Harvard şablonu HTML'e, WeasyPrint ile iş parçacığında PDF'e dönüşür. Diske yazılmaz.
7. **Şimdi ilan bul (`POST /jobs/search`).** Ayrıntısı 2.3'te.
8. **İlan listeleri (`/vault/jobs`).** Beğen, başvurdum, gizle. Mühürlü saklanır.
9. **İlan uyarısı.** Kullanıcı saat seçer (ücretsiz planda en fazla 3). Zamanlayıcı her saat başı vadesi gelenleri sırayla arar, yeni ilanları e-postayla yollar.
10. **Mülakat (`/interview/*`).** Kategori havuzu sabittir. "AI ek soru üretsin" ve "cevabıma geri bildirim" LLM çağırır.

### 2.2 Ana akış

```mermaid
flowchart TD
    A(["Kullanıcı"]) --> B["Kayıt / giriş, JWT"]
    B --> C{"Onay verildi mi?"}
    C -->|hayır| C1["Aydınlatma + açık rıza ekranı"] --> C
    C -->|evet| D["PDF yükle"]
    D --> E["Doğrula: boyut, tür, şifreli değil"]
    E --> F["pdfplumber: metin + linkler (iş parçacığı)"]
    F --> G["LLM: CV şemasına çıkarım, gerekirse tekrar"]
    G --> H["Ekranda CV, kullanıcı düzeltir"]
    H -->|isteğe bağlı| H1[("Kasa: mühürlü CV")]
    H --> I{"Ne yapılacak?"}

    I -->|ilan metni yapıştır| J["Eşleşme analizi"]
    J --> K{"Trafik ışığı"}
    K -->|APPROVED / WARNING| L["Uyarlama: LLM + korumalar"]
    L --> M["PDF üret (WeasyPrint)"]
    M --> N(["ATS uyumlu PDF indir"])
    K -->|LOCKED| K1(["Eksikler + mülakat kısayolu"])

    I -->|Şimdi ilan bul| P["İş arama hattı (bkz. 2.3)"]
    P --> Q(["Puanlı ilan kartları"])
    Q -->|beğen / başvurdum / gizle| H2[("Kasa: ilan listeleri")]

    I -->|uyarı kur| R["Saat seç, kaydet"]
    R --> R1[("Kasa: uyarı + iletişim")]
    R1 --> S["Zamanlayıcı saat başı"]
    S --> P
    S --> T(["E-posta: yeni ilanlar"])

    I -->|mülakat| V["Soru havuzu / AI ek soru / geri bildirim"]
```

### 2.3 İş arama dizisi (en uzun ve en pahalı akış)

```mermaid
sequenceDiagram
    autonumber
    participant UI as web/ SPA
    participant API as POST /jobs/search
    participant Q as build_query
    participant WS as OpenAI web araması
    participant F as Filtreler
    participant LC as LinkChecker
    participant SITE as Şirket sayfası
    participant AN as MatchAnalyzer.analyze_normalized
    participant LLM as OpenAI LLM
    participant EMB as OpenAI embeddings
    participant DB as usage_logs

    UI->>API: CV (ekrandaki), şehir, filtreler
    API->>API: JWT + onay + kota kontrolü
    API->>Q: sadece unvanlar ve beceriler (kişisel veri yok)
    Q->>WS: tek istek, doğal sorgu: "pozisyon" iş ilanı şehir yıl başvuru
    alt 3'ten az ilan
        Q->>WS: yedek: "pozisyon" job opening şehir apply
    end
    WS-->>Q: JSON liste + aranan sayfalar
    Q->>F: derin bağlantı süzgeci, aracı portal reddi, iletişim bilgisi maskeleme
    F->>LC: alıntılanmamış adresler
    LC->>SITE: GET, Range ilk 64 KB, 3 sn / toplam 4 sn bütçe
    SITE-->>LC: 200-206 / 3xx / 404 / "ilan kaldırıldı"
    F->>F: yer filtresi (81 il), tarih filtresi, ölü link, 45 dk önbellek
    API->>LLM: CV becerilerini BİR KEZ normalleştir
    loop en çok 2 x limit ilan, aynı anda 3
        API->>AN: ilan özeti + CV
        AN->>LLM: ilanı oku
        AN->>LLM: ilan becerilerini normalleştir
        AN->>EMB: gereksinim + CV becerileri
        AN->>LLM: hakem (belirsizler)
        AN-->>API: puan, renk, eksikler (puansız ilan atılır)
    end
    API->>DB: token kullanımı
    API-->>UI: sıralı ilanlar + "Aranan: ..." + atılan sayısı
```

---

## 3. Darboğaz ve performans analizi

### 3.1 Kayıtlarda görülen süreler

| Adım | Ölçülen | Kaynak |
|---|---|---|
| CV ayrıştırma (tek LLM çağrısı) | 22-27 sn, 1.3-1.8k çıktı tokeni | `cv_parsed duration_ms=22229..27536` |
| Web araması (bir tur) | 5-35 sn; boş dönerse ikinci tur +5-10 sn | `job_search_answer` zaman damgaları |
| Link kontrolü | 0.5-11 sn | `15:45:19,940 → 15:45:31,119` (6 adres) |
| İlan başına puanlama | 2-6 sn (4-6 model çağrısı) | `job_posting_parsed`, `semantic_match`, `judge` |
| Bir "Şimdi ilan bul" tıklaması | yaklaşık 40-60 sn | istek başı ile `POST /jobs/search 200` arası |

### 3.2 Darboğazlar

| # | Darboğaz | Tür | Kök neden | Öneri | Öncelik |
|---|---|---|---|---|---|
| D1 | **CV her ilanda yeniden normalleştiriliyor** | Gereksiz iş, tutarsızlık | `MatchAnalyzer.analyze` her ilan için `normalize_cv` çağırıyor. İlanlar aynı anda 3'lü puanlanıyor ve normalleştiricinin önbelleği istek başına yeni. Önbellek dolmadan 3 çağrı birden gidiyor (cache stampede). Kayıtta aynı CV için `skills_model terms=20` üç kez geliyor, sonuçlar `accepted=7/8/9`. Aynı CV her ilanda farklı beceri setiyle puanlanıyor, embedding önbelleği de ıskalıyor (`requested=46` her seferinde). | CV'yi aramanın başında **bir kez** normalleştir ve normalleşmiş CV'yi ilanlara geçir (`analyze_normalized`). Ya da normalleştiriciye tek-uçuş kilidi (single-flight) ekle. Model normalleştirmesinde `temperature=0`. | Yüksek (hızlı kazanım) |
| D2 | **Uzun, senkron HTTP istekleri** | Senkron blokaj | Arama, puanlama ve CV okuma isteğin içinde bitiyor; istek 40-60 sn açık kalıyor. Barındırma servislerinin proxy'leri genelde 30-100 sn'de isteği kesiyor. | İş + sorgulama deseni: `POST` bir iş kimliği döner, arayüz SSE ya da kısa aralıklı sorgu ile ilerlemeyi alır. İlanlar puanlandıkça tek tek gönderilir (ilk sonuç 25 sn civarında görünür). | Yüksek (canlıya çıkmadan önce) |
| D3 | **CV ayrıştırma 22-27 sn** | Gecikme | Bütün CV tek yapılandırılmış çağrıda çıkarılıyor. Süreyi çıktı token sayısı belirliyor. | (a) İletişim bilgileri ve linkler zaten kodla bulunuyor, modele yazdırma. (b) Bölümleri (deneyim, eğitim, projeler) paralel küçük çağrılara böl. (c) Aynı dosya için süreç belleğinde PDF özetine (SHA-256) göre kısa ömürlü önbellek; diske yazılmaz. (d) Arayüzde ilerleme adımları. | Orta |
| D4 | **Web araması seri ve değişken** | Gecikme, belirsizlik | Dar arama boş dönerse geniş arama ondan **sonra** başlıyor. Model sonucu her seferinde farklı. | Dar ve geniş aramayı **aynı anda** başlat, dar sonuç yeterliyse genişi iptal et. Aynı (unvan, şehir, filtre) için 30-60 dk süreç içi sonuç önbelleği (kişisel veri içermez). | Orta |
| D5 | **İlan başına 4-6 model çağrısı** | Maliyet, rate limit | Her ilan özeti tam analiz hattından geçiyor: ilan okuma, beceri normalleştirme, embeddings, hakem. 5 ilan yaklaşık 25 çağrı. Doldurma ile 10 ilana kadar çıkabiliyor. | Toplu işle: bütün ilan özetlerini **tek** yapılandırılmış çağrıda oku, bütün gereksinimlerin embedding'ini tek partide al, hakemi ilanlar arası tek çağrıda yap. Çağrı sayısı yaklaşık 25'ten 4-5'e iner. | Orta |
| D6 | **OpenAI tek hata noktası (SPOF)** | SPOF, rate limit | CV okuma, arama, puanlama, embeddings, mülakat hepsi tek sağlayıcıda ve tek API anahtarında. Geçici hatalar tekrar deneniyor ama devre kesici yok. Kesintide ürünün tamamı durur. Çok kullanıcıda bütün istekler aynı kurum limitini paylaşır (429). | Devre kesici (art arda hatada bir süre doğrudan 503 ve açık mesaj). Süreç genelinde LLM eşzamanlılık sınırı (semafor) ve 429 başlıklarına göre bekleme. Embeddings çökerse sözlük + birebir eşleşmeyle "sınırlı puan" yedeği. | Orta |
| D7 | **Uyarı zamanlayıcısı web süreci içinde ve seri** | SPOF, kapasite | `alert_loop` web sürecinde bir `asyncio` görevi ve yalnızca tek süreçte açık olabilir. `run_due` kullanıcıları `for` döngüsüyle sırayla çalıştırıyor. Saatlik tavan `ALERTS_MAX_RUNS_PER_HOUR=10`, bir çalışma 40-60 sn. Herkes 09:00'u seçerse saatte 10 kişi aranır, kalanlar sonraki saatlere kayar. Süreç yeniden başlarsa döngü de durur. | Ayrı işçi süreci (arq / RQ / Celery ya da barındırıcının cron'u). Semaforla 3-5 eşzamanlı çalışma. Aynı saate yığılmayı dakikalara dağıtmak için jitter. `claim` ile kilitleme zaten var, korunmalı. | Orta (kullanıcı sayısı arttıkça yüksek) |
| D8 | **Süreç içi durum** | Ölçeklenme | Giriş hız sınırı, embedding önbelleği (5000), ilan okuma önbelleği süreç belleğinde. Birden çok işçiyle her işçinin ayrı sayacı ve soğuk önbelleği olur. | Çok işçiye geçerken Redis: hız sınırı, embedding ve ilan önbelleği, iş kuyruğu. | Düşük (şimdilik) |
| D9 | **SQLite** | Yazma kilidi | Geliştirmede SQLite tek yazıcılı. Zamanlayıcı ile kullanıcı istekleri aynı anda yazarsa beklemeler olur. | Canlıda PostgreSQL (destek zaten var: `postgresql+asyncpg`, havuz ayarları hazır). | Düşük (canlıda zorunlu) |
| D10 | **Link kontrolü** | Gecikme | Adres başına 6 sn zaman aşımı, 5 paralel, sayfanın ilk 300 KB'ı okunuyor. Yavaş bir site bütün aramayı bekletiyor. | Zaman aşımını 3 sn'ye indir. `Range: bytes=0-65535` ile daha az veri çek. Toplam süre bütçesi koy (örneğin 4 sn): bitmeyenleri "doğrulanamadı" say. | Düşük (hızlı kazanım) |
| D11 | **PDF üretimi** | CPU | WeasyPrint CPU'ya bağlı. İş parçacığında ve sınırlı eşzamanlılıkla çalışıyor (doğru). Yükte kuyruk oluşur. | Şimdilik yeterli. Yük artarsa ayrı işçiye taşı ya da aynı içerik için kısa ömürlü önbellek kullan. | Düşük |

**Durum (15 Aralık 2026):** D1, D4 ve D10 uygulandı (`query_builder.py`, `cache.py`, `links.py`, `searcher.py`,
`analyzer.analyze_normalized`). Model sıcaklığı zaten `LLM_TEMPERATURE=0` ile gönderiliyordu; asıl tutarsızlık aynı
anda giden üç normalleştirme çağrısından geliyordu. İş araması her istekte tek bir doğal sorguyla yapılıyor (`"<pozisyon>" iş ilanı <şehir> <yıl> başvuru`). 3'ten
az ilan dönerse İngilizce tek bir yedek sorgu çalışıyor. Site yasağı 22 Aralık 2026'da kaldırıldı:
bütün siteler gösteriliyor, LinkedIn'in herkese açık araması doğrudan soruluyor (`linkedin.py`). D2, D5 ve D6 sırada.

### 3.3 Darboğazların akıştaki yeri

```mermaid
flowchart LR
    P["CV yükle"] --> PA["LLM ayrıştırma<br/>D3: 22-27 sn"]
    PA --> S["Şimdi ilan bul"]
    S --> W["Web araması<br/>D4: 5-35 sn, seri tekrar"]
    W --> L["Link kontrolü<br/>D10: en çok 11 sn"]
    L --> SC["İlan başına puanlama<br/>D1: CV her seferinde yeniden<br/>D5: ilan başına 4-6 çağrı"]
    SC --> R["Cevap<br/>D2: 40-60 sn açık istek"]
    W -.-> O[("OpenAI<br/>D6: SPOF, 429")]
    PA -.-> O
    SC -.-> O
    T["Zamanlayıcı<br/>D7: web süreci içinde, seri, saatte 10"] --> W
```

### 3.4 Önerilen sıra

1. **Hızlı kazanımlar (1-2 gün):** D1 (CV'yi bir kez normalleştir), D10 (link süresi ve bütçe), D4 (dar ve geniş aramayı paralel başlat). Bir aramada beklenen kazanç: 5-15 sn ve yaklaşık 2 LLM + 2 embedding çağrısı, ayrıca daha tutarlı puanlar.
2. **Canlıya çıkmadan önce:** D2 (iş + SSE ile akış), D6 (devre kesici, eşzamanlılık sınırı), D9 (PostgreSQL), D7 (zamanlayıcıyı ayrı işçiye al).
3. **Ölçek gerektiğinde:** D5 (toplu çağrılar), D8 (Redis), D3 (paralel CV çıkarımı).

### 3.5 Sınırlar

- Süreler tek kullanıcılı yerel ölçüm. Gerçek kapasite için `locust` ya da `k6` ile OpenAI taklitli (mock) bir yük testi gerekir.
- OpenAI web aramasının süresi ve sonuçları her çalıştırmada değişiyor. Tabloda gözlenen aralık verildi.
