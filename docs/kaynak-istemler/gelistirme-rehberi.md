# Hirelign Panel: geliştirme rehberi

Sürüm: 1 · 21.12.2026 · Durum: **Dal test edildi ve GitHub'da.**

Bu belge geliştirmeyi yapacak kişi içindir. Depoya erişimin ve bu dosya yeterlidir; başka bir belge ya da sohbet geçmişi gerekmez. Kodun davranışı bu belgeyle çelişirse önce sor, tahminle ilerleme.

| | |
|---|---|
| Depo | `[özel çalışma deposu]` (gizli depo, erişim gerekir) |
| Başlangıç dalı | `yusuf-panel` |
| Başlangıç commit'i | `8807c86` (`8807c86a6fe70a6458ed0e64202a681e7e775846`) |
| Hedef dal | `yusuf-panel`. `main` dalına doğrudan push ya da birleştirme **yapılmaz**, grup onayı gerekir |

**İçindekiler**
1. Ne yapıyoruz
2. Değişmez kurallar
3. Kurulum
4. Kod haritası
5. Çalışma düzeni
6. Adımlar (G1–G10; tanıtım sitesi ve CRM bağlantısı: G10)
7. API sözleşmesi
8. Ekranlar ve metinler
9. Test ve kabul
10. Bilinen tuzaklar
11. Açık konular ve varsayımlar

---

# 1. Ne yapıyoruz

Hirelign, adayın CV'sini bir iş ilanıyla karşılaştırır, uyum skorunu ve skoru neyin düşürdüğünü gösterir, istenirse CV'yi o ilana göre düzenler. Bu depoda üç parçası var:

- **Motor:** FastAPI (`app/`). CV ve ilan okuma, skor, CV üretimi, hesaplar, şifreli kasa.
- **Web uygulaması:** derlemesiz JavaScript (`web/`). Motor tarafından sunulur.
- **Chrome eklentisi:** WXT + React + TypeScript (`extension/`). Adayın açtığı ilanı okuyup skoru yan panelde gösterir.

Depo dışında iki parça daha var, ikisi de senin bilgisayarında:
- **Tanıtım sitesi:** depodaki `site/` klasörüne yerleşir, motor `/` adresinde sunar.
- **CRM (v6):** ekibin iç ekranı. Ayrı program, ayrı veri tabanı, port 8020. Motor ona kullanım olaylarını gönderir.

Bağlantıları ve kurulumları **G10**'da.

## 1.1 Yeni akış
```
/  (tanıtım sitesi: ana sayfa, paketler, biz kimiz, SSS)
   └─ Giriş yap ─► /panel/ ─► KVKK onayı ─► ilk giriş mi?
                                              ├─ evet ─► Tutorial 1 → 2 → 3 ─► Panel
                                              └─ hayır ───────────────────────► Panel

Panel: arama ─► ilan kartı ─► "Kaydet" ─► "İlana git" ─┐
Adayın kendi bulduğu ilan ─────────────────────────────┤
                                                       ▼
                     Eklenti: "Uyumu gör" ─► skor ─► "İlanı kaydet" ─┐
Panelde "İlan metni yapıştır" ─► skor ─► kaydet ─────────────────────┤
                                                                     ▼
                     Panel: Kayıtlı ilanlar ─► "Bu ilana özel CV üret" ─► PDF
                                    └─ "Başvurdum" ─► Başvurulan ilanlar
```

## 1.2 İstekler
| # | İstek | Adım |
|---|---|---|
| R1 | Ana adreste tanıtım sitesi. **Tasarımını ve içeriğini başka ekip arkadaşları hazırlıyor**; burada yalnız adres ve bağlantı işi var | G8, G10 |
| R2 | Giriş yapınca panele geçiş | G8 |
| R3 | İlk girişte bir kez tutorial: profil → eklenti kurulumu → panelin kullanımı | G7 |
| R4 | Sol üstte hamburger menü: profil, biz kimiz, paketler, mülakatlar, kayıtlı ilanlar, başvurulan ilanlar, TR/EN | G5 |
| R5 | Orta üstte büyük arama çubuğu (pozisyon ve alan), altında filtreler: çalışma şekli, deneyim, şehir | G5 |
| R6 | Sağ üstte kaydırılabilir kayıtlı ilanlar, altında başvurulan ilanlar | G5 |
| R7 | Altta mülakat ve skill set sayfalarına götüren iki panel | G5 |
| R8 | Kayıtlı ilandan ilana özel CV üretimi, 65 puanın altında da açık | G3 |
| R9 | Skor eklentide hesaplanır, ilan oradan kaydedilir | G1, G2, G6 |
| R10 | Eklenti, web akışıyla aynı motoru ve aynı tam CV'yi kullanır | G1 |
| R11 | İyi / Orta / Zayıf eşleşme ve Çok / Orta / Az Uyumlu etiketleri | G5 |
| R12 | Elle eklenen beceri skora girer, ayrı işaretlenmez | G4 |
| R13 | Kayıtlı ilanda gereksinimler ve ilana giden bağlantı bulunur | G2 |
| R14 | CV üretimi için tam CV şifreli saklanır | G4 |
| R15 | Kanıt bankası (satır satır onay ekranı) kalkar, yerine CV düzenleme ekranı geçer | G4, G9 |
| R16 | Eklentisiz analiz: panelde ilan metni yapıştırma | G5 |
| R17 | Eklenti şimdilik elle kurulur (Chrome Web Mağazası sonra) | G6, G7 |
| R18 | İlan okumadaki bağlam süzgeci kalır, ayarla kapatılabilir | G1 |
| R19 | Tanıtım sitesi ve CRM motora bağlanır | G10 |

## 1.3 Kapsam dışı
Ödeme alma · üretilen CV'leri hesapta saklama · Chrome Web Mağazası yayını · eklentinin İngilizce arayüzü · Firefox · mobil uygulama · sitelere otomatik başvuru · tanıtım sitesinin tasarımı · eski Streamlit istemcisine (`frontend/`) yeni özellik.

---

# 2. Değişmez kurallar

Bunlar ürün kararıdır. Bir adım bunlardan birini bozuyorsa adım yanlıştır, sor.

1. **Skoru yapay zekâ hesaplamaz.** Puan `app/services/scoring/formula.py` içindeki saf fonksiyondan çıkar. Bu dosya bu işte **değişmez**.
2. Skorun göründüğü her bölümde şu cümle yazar: **"Uyum skoru işe alınma şansı değildir."** (EN: "The fit score is not a chance of being hired.")
3. **"Başvur" ya da "başvurma" yönlendirmesi yok.** "Başvurdum" yalnız adayın kendi işaretidir.
4. **Uydurma yok.** CV'de olmayan beceri, kurum, tarih ya da sayı üretilmez. `app/services/hallucination/` ve `tailoring` denetimleri gevşetilmez.
5. **KVKK:** açık rıza ve yurt dışı aktarım onayı olmadan CV işlenmez. CV alan her uç `ConsentedUserDep` kullanır. Pazarlama izni ayrı ve isteğe bağlıdır.
6. **Saklananlar:** tam CV (şifreli), kayıtlı ilan kartları ve gereksinimleri (şifreli). **Saklanmayanlar:** yüklenen PDF, ilanın tam metni, üretilen CV, mülakat cevapları.
7. **Tarayıcıda CV saklanmaz.** `localStorage`, `sessionStorage`, `IndexedDB` ve servis çalışanı önbelleğine CV ya da ilan yazılmaz. `tests/test_web_app.py` bunu denetler.
8. **Loglarda** CV, ilan metni, beceri adı, e-posta ve ilan adresi bulunmaz. İlan adresi URL yolunda ya da sorgusunda taşınmaz; `job_id` kullanılır.
9. **Anahtarlar yalnız sunucuda.** `OPENAI_API_KEY`, `VAULT_KEY`, `ENGINE_KEY` web'e, eklentiye, loga ya da commit'e girmez. `.env` commit edilmez.
10. **Eklenti yalnız adayın açtığı ilanı**, aday isteyince okur. Arka planda ilan toplama ya da gezinme kaydı yoktur. İzin listesi genişletilmez.
11. **Sessiz düşürme yok.** Skora girmeyen ama ilanda yazan her koşul adaya görünür ("Skora girmeyen koşullar").
12. Yapay zekâ çıktısı şemayla doğrulanır (motorda Pydantic, eklentide zod). Geçersizse anlaşılır hata gösterilir, uygulama çökmez.
13. **Örnek ve test verisi kurgusaldır:** aday "Can Yalın", şirketler "Örnek … A.Ş.". Gerçek CV depoya girmez.
14. Arayüz dili sade Türkçe, adaya **"sen"** diye seslenir. "Devrim", "kesinlikle", "mükemmel eşleşme" gibi ifadeler kullanılmaz.
15. **Yeni bağımlılık eklemeden önce sor.** Web tarafı derlemesiz kalır: çatı ya da paketleyici yok.

---

# 3. Kurulum

Gerekenler: Python 3.12, Node 22 ya da üstü, Git, Chrome. Komutlar PowerShell içindir ve depo kökünde çalışır. macOS / Linux'ta `.venv\Scripts\python` yerine `.venv/bin/python` yaz.

```powershell
git clone [özel çalışma deposu]
```
```powershell
cd cookiez-project
```
```powershell
git switch yusuf-panel
```
```powershell
python -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

## 3.1 Anahtarsız geliştirme (günlük işin çoğu)
Gerçek sunucu, sahte model. Ücret ve ağ yok.
```powershell
.venv\Scripts\python -m scripts.demo_server
```
`http://localhost:8000`, kullanıcı `demo`, şifre `Hirelign-Sunum-2026` (yalnız tek kullanımlık demo veri tabanı için). Yüklenen her CV örnek CV olarak okunur: `docs/frontend/demo/ornek-cv.pdf`. Örnek ilanlar aynı klasördedir. Farklı renk bantları için hangi ilanın kullanılacağı `scripts/demo_server.py` dosyasının başında yazar.

## 3.2 Gerçek ayarlarla çalıştırma
1. `.env.example` dosyasını `.env` olarak kopyala. Doldurulacaklar:

| Ayar | Değer |
|---|---|
| `ENVIRONMENT` | `development` |
| `VAULT_KEY` | Aşağıdaki komutla üret. Kaybolursa kayıtlı CV'ler açılmaz |
| `AUTH_SECRET_KEY` | İsteğe bağlı. Boşsa her yeniden başlatmada oturumlar düşer |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:8501,chrome-extension://ccjielhifjhffkejjghkljcofelkdehg` |
| `EMAIL_SIGNUP_ENABLED` | `true` |
| `PUBLIC_BASE_URL` | `http://localhost:8000` |
| `MAIL_TO_CONSOLE` | `true`: doğrulama bağlantısı terminale yazılır |
| `CRM_BASE_URL`, `ENGINE_KEY` | CRM bağlantısı, bkz. G10.3. Boşsa CRM kapalıdır |
| `OPENAI_API_KEY` | **Yusuf'tan iste.** Gerçek modelle deneme ücretlidir, bkz. 9.3 |

```powershell
.venv\Scripts\python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
2. Veri tabanı. PostgreSQL ayarlanmazsa `local_data/` içinde SQLite kullanılır.
```powershell
.venv\Scripts\python -m alembic upgrade head
```
3. Motor:
```powershell
.venv\Scripts\python -m uvicorn app.main:app --reload
```
4. PDF üretimi WeasyPrint ister. Windows'ta MSYS2 ve Pango kurulumu gerekir; adımlar `README.md` → "Installing the PDF engine". Kurulu değilse uygulama çalışır, yalnız PDF `503 pdf_engine_unavailable` döner. Denetimi:
```powershell
.venv\Scripts\python -m scripts.render_pdf --check
```

## 3.3 Eklenti
1. `extension\.env.example` dosyasını `extension\.env` olarak kopyala. İçindeki açık anahtar gizli değildir, eklentinin kimliğini sabitler.
2. Kur ve derle:
```powershell
npm --prefix extension install
```
```powershell
npm --prefix extension run build
```
3. `chrome://extensions` → Geliştirici modu → "Paketlenmemiş öğe yükle" → `extension\.output\chrome-mv3`. Kimlik `ccjielhifjhffkejjghkljcofelkdehg` olmalı.

## 3.4 Başlamadan önce temel ölçüm
Hiçbir şey değiştirmeden 9.1'deki bütün komutları koş ve sonuçları not et. Kırmızı bir test varsa **önce bildir**; sonradan "ben mi bozdum" sorusu kalmasın.

---

# 4. Kod haritası

## 4.1 Motor (`app/`)
| Yer | İş |
|---|---|
| `api/routes/match.py` | `/match/analyze` (CV gövdede), `/match/optimize` |
| `api/routes/match_mine.py` | `/match/analyze-mine` (eklentinin ucu) |
| `api/routes/vault.py` | Kayıtlı CV, kayıtlı ilanlar, ilan uyarısı |
| `api/routes/users.py` | Hesap, kariyer durumu, veri kopyası, silme |
| `api/routes/jobs.py` | İlan arama |
| `api/quota.py` | `require_quota`: aylık kota ve kişi başına tek istek. **Model çağıran her uçta olmalı** |
| `services/match/mine_flow.py` | analyze-mine'ın bütün akışı |
| `services/match/mine.py` | analyze-mine yanıtını kurar |
| `services/match/analyzer.py`, `optimizer.py`, `gate.py` | Analiz, CV üretimi, 65 kapısı |
| `services/job_posting/` | İlan okuma: `parser.py`, `sections.py` (bölümler ve bağlam süzgeci), `cache.py` |
| `services/scoring/` | Skor. **Değişmez** |
| `services/vault/service.py` | Şifreli kasa |
| `services/jobs/` | Arama; `precheck.py` hızlı uyum etiketi üretir |
| `services/evidence/` | Kanıt bankası. Bir kısmı kalacak, bkz. G9 |
| `schemas/` | Pydantic modelleri |
| `services/crm/` | CRM bağlantısı: `events.py` (giden gövdeler), `outbox.py` (sıra), `sender.py` (gönderici), `client.py` (HTTP) |
| `db/audit.py` | Tablo ve sütun adlarını denetler: `cv`, `job`, `skill`, `score` gibi kelimeler yasak |
| `web.py` | Web uygulamasını ve siteyi sunar |

**Kasa:** `vault_items` tablosu, hesap ve tür başına tek şifreli kayıt. Türler: `profile` (tam CV), `jobs` (kayıtlı ilanlar), `alert`, `contact`, `evidence`.

**Göçler:** `migrations/versions/`, son sürüm **012**. Yeni göç 013'ten başlar.

## 4.2 Web (`web/`)
| Dosya | İş |
|---|---|
| `js/app.js` | Durum (`state`), `render()`, ekranların çoğu |
| `js/api.js` | Bütün istekler ve hata kodu → metin anahtarı eşlemesi |
| `js/i18n.js` | Genel TR/EN metinler |
| `js/jobs.js`, `saved.js`, `interview.js`, `career.js`, `alerts.js`, `consent.js` | Ekran modülleri. Kendi `TEXT` nesneleri var: `[EN, TR]` |
| `js/cvedit.js`, `editor.js`, `wizard.js` | CV taslağı, düzenleme ekranı, "CV'm yok" formu |
| `js/flow.js` | Beceri ve dil ekleme kuralları |
| `sw.js`, `manifest.webmanifest` | PWA |

Kalıp: ekran modülleri **saf çizim** yapar; `h` (öğe kurucu), dil ve işleyiciler `ctx` ile verilir, ağ çağrısını `app.js` yapar. Metin her zaman metin olarak basılır; `innerHTML` yasaktır ve test bunu denetler. Yeni modüller aynı kalıbı izler.

## 4.3 Eklenti (`extension/`)
| Yer | İş |
|---|---|
| `entrypoints/background.ts`, `sidepanel/`, `options/`, `reader.ts`, `dugme.ts` | Giriş noktaları |
| `src/lib/api/schema.ts` | analyze-mine yanıtının zod şeması. **Katıdır: bilinmeyen alan hatadır** |
| `src/lib/api/client.ts`, `kaydet.ts` | İstekler |
| `src/lib/kayit/govde.ts` | Kaydetme gövdesi |
| `src/lib/ui/copy.ts` | Bütün arayüz metinleri |
| `src/lib/reading/` | İlan okuma katmanları. Bu işte **değişmez** |

## 4.4 Sözleşmeler
`contracts/*.schema.json` dosyaları Pydantic modellerinin JSON şemasıdır; `contracts/examples/` örnekleri iki tarafta da test edilir. Model değişince ikisi de aynı commit'te güncellenir.

---

# 5. Çalışma düzeni

1. Her adım için `yusuf-panel` üstünden bir dal aç: `panel/g1-motor`, `panel/g2-kayit` gibi.
2. Önce testi yaz ve kırmızı gör, sonra kodu yaz.
3. Yalnız ilgili dosyaları adıyla ekle. `git add -A` ve `git add .` kullanma.
4. Adım bitince 9.1'deki komutları koş, `yusuf-panel` hedefli PR aç. PR açıklamasına: ne değişti, hangi kabul ölçütleri geçti, ne denenmedi, ekran değiştiyse ekran görüntüsü.
5. Birleşmeden sonraki adıma geç.
6. Motorda uç ya da hata kodu değiştiyse belgeyi yeniden üret (unutursan test kırılır):
```powershell
.venv\Scripts\python -m scripts.export_api_contract
```

## Sıra
```
G1 Motor ─► G2 Kayıtlı ilan ─► G3 CV üretimi ─┐
     └────► G4 Profil ────────────────────────┼─► G5 Panel ─► G7 Tutorial ─► G9 Temizlik
G2 ───────► G6 Eklenti ───────────────────────┘
G5 ───────► G8 Adresler ─► G10 Site ve CRM bağlantıları
G10.2 ve G10.3 (CRM'i çalıştırıp motora bağlamak) kod gerektirmez, en başta yapılabilir.
```
**G1 ile G6'nın şema kısmı birlikte birleşmelidir** (bkz. 10, madde 1).
**Durma noktası:** G1 ve G6 bitince Yusuf gerçek ilanlarla skoru dener (9.3). Sonuç onaylanmadan G5'e geçme.

---

# 6. Adımlar

## G0. Hazır gelenler (senin işin değil)
`yusuf-panel` dalı teslimden önce şunları içerir:
- Eklenti dalının tamamı ile ekibin 21.12.2026 tarihli son sürümünün birleşmiş hâli.
- Ekipten gelenler: `app/services/jobs/precheck.py`, 15 sonuçlu arama, uyum etiketleri, Kariyer.net için "eklentiyi kullan" yönlendirmesi, `web/js/jobs.js` içindeki `compatInfo`, `isKariyer`, `matchBand`.
- 001–012 göçleri tek zincir.
- İlan araması artık aylık kotadan düşer (`WebSearchSource` içindeki `meter`). Ekibin araması ilanları puanlamadığı için bu sayım kaybolmuştu. `build_job_search(..., meter=meter)` satırını kaldırma.

**Teslimdeki test sonucu (21.12.2026):** motor 9194 geçti, 338 atlandı; web 111; eklenti 424 birim ve 5 uçtan uca; ruff ve mypy temiz. Atlananlar: 242 PDF (Pango o bilgisayarda kurulu değil), 55 gerçek model (`--live`, bilerek kapalı), 41 PostgreSQL. Sende kuruluysa daha az test atlanır; PDF testleri birleşmiş hâlde henüz koşulmadı, kırmızı çıkarsa bildir.

Doğrulaması 3.4'teki temel ölçümdür. `app/services/jobs/precheck.py` yoksa yanlış daldasın.

---

## G1. Eklenti ucunu tam CV'ye ve satırlı metne geçir (R10, R18)

### Neden
Puanlama motoru iki yolda da aynı, ama girdileri farklı:

| | Web `/match/analyze` | Eklenti `/match/analyze-mine` (bugün) |
|---|---|---|
| CV | Tam CV | Kanıt bankası (yalnız onaylı satırlar) |
| İlan metni | Olduğu gibi | `squeezed(...)` ile **tek satıra indirilmiş** |

`sections.py` bölüm başlıklarını satırlardan tanır. Tek satırda başlıklar kaybolur; örneğin yalnız "Görevler" bölümünde geçen Tableau zorunlu koşul sayılır.

### Yapılacaklar

**1. `app/services/match/mine_flow.py`**
```python
text = body.job_text                              # satırlar korunur
if len(squeezed(text)) < settings.analyze_mine_min_chars:
    raise ValidationAppError("The posting text is too short.")
...
cv = await parts.vault.load_cv(user.id)           # load_evidence yerine
version = bank_version(cv)                        # app.services.evidence.approval
key = analysis_key(user_id=str(user.id), evidence_version=version, job_text=text, ...)
...
job, scored = await analyzer.analyze_scored(cv, text, language=body.language)
result = build_mine_response(
    scored, bank_rows(cv), title=job.job_title, posting=job, evidence_version=version, ...
)
```
`squeezed` yalnız uzunluk ölçer. CV yoksa `load_cv` zaten `404 saved_cv_not_found` atar. Dosyanın ve rotanın açıklama satırlarını da güncelle. Sıra aynı kalır: uzunluk → hız sınırı → kota → CV → önbellek → analiz.

**2. `app/services/match/analyzer.py`, `analyze_scored`:** ilk değer olarak başlık yerine `JobPosting` döndür (`return job, scored`). Tek çağıranı `mine_flow.py`. `job`, `analyze` ucunun döndürdüğü gibi **normalize edilmemiş** hâldir; `/optimize` bunu bekler.

**3. `app/schemas/mine.py`, `AnalyzeMineResponse`:** `schema_version: Literal[2]`, yeni alan `posting: JobPosting`. `evidence_version` adı değişmez, artık kayıtlı CV'nin sürümüdür.

**4. `app/services/match/mine.py`, `evidence_line`:** karşılanan becerinin satırı bulunamazsa hata atma, `match.candidate.original` döndür. Elle eklenen beceri ve kişisel bilgi süzgecine takılan satır için gerekir. `match.candidate is None` durumunda hata kalır. `build_mine_response` fonksiyonuna `posting` parametresi ekle.

**5. `app/services/job_posting/cache.py`, `normalized_text`:** önbellek anahtarı satır sonlarını ayırsın. Bugün satırlı ve tek satır metin aynı anahtarı alıyor; kötü okunmuş ilan iyi metne de dönebilir.
```python
clean = unicodedata.normalize("NFC", _without_invisible(text))
lines = (" ".join(line.split()) for line in clean.splitlines())
return "\n".join(line for line in lines if line)
```
Aynı satırdaki fazla boşluk ve boş satır hâlâ fark yaratmaz.

**6. Süzgeç ayarı.** `app/core/config.py`:
```python
# Drop names that appear only in the company text or benefits (sections.drop_out_of_context).
job_posting_context_filter: bool = True
```
- `build_job_posting_parser` ayarı `LLMJobPostingParser`'a `context_filter` olarak verir.
- `parser.py` yalnız `drop_out_of_context` çağrısını koşula bağlar; kapalıyken `out_of_context = []`. `split_duties` her durumda çalışır.
- `analysis_cache.py` içindeki `KEY_SETTINGS` listesine eklenir.
- `.env.example` içine `# JOB_POSTING_CONTEXT_FILTER=true` satırı.
- Varsayılan **açık**. Web ve eklenti aynı okuyucuyu kullandığı için ikisini birden etkiler.

**7. Sözleşme:** `contracts/analyze-mine.v1.schema.json` → `analyze-mine.v2.schema.json`. Bütün `examples/analyze-mine.*.json` dosyaları sürüm 2 ve `posting` ile güncellenir. Dosya adını kullanan testler: `test_mine_contract.py`, `test_mine_kosullar_f3.py`, `test_mine_more_count_f4.py`.

### Güncellenecek testler
`test_analyze_mine_api.py`, `test_analyze_mine_guards.py`, `test_analyze_mine_limits.py`, `test_analyze_mine_round2.py`, `test_mine_build.py`, `test_mine_response.py`, `test_analysis_cache*.py`, `test_reading_key_f3.py`, `test_job_posting_f3_gemini_ek.py`, `test_f5_*.py`. Kanıt bankası kuran testler artık `save_cv` ile tam CV kaydeder. **Test silinmez**; yalnız değişen davranışın beklentisi güncellenir ve PR'da yazılır.

### Kabul
- [ ] Aynı CV ve aynı ilan metni `/match/analyze` ile `/match/analyze-mine` uçlarında **aynı skoru** verir (sahte modelle).
- [ ] Metin modele satır sonlarıyla gider (sahte modele gelen istek denetlenir).
- [ ] Yalnız "Görevler" bölümünde geçen araç zorunlu listesinde değildir.
- [ ] Satırlı ve tek satır metin farklı önbellek anahtarı alır; yalnız boşluk farkı olanlar aynı anahtarı alır.
- [ ] Kayıtlı CV yoksa 404 `saved_cv_not_found` döner ve model çağrılmaz.
- [ ] CV değişince eski analiz önbellekten dönmez.
- [ ] Elle eklenen beceri karşılanan koşul olur, yanıt hata vermez.
- [ ] `test_zor_ilanlar.py` süzgeç açıkken geçer; kapalıyken süzgecin çalışmadığını gösteren bir test vardır.

---

## G2. Kayıtlı ilanda gereksinimler (R13)

### Yapılacaklar
**1. `app/schemas/vault.py`**
- `SavedJobWrite` ve `SavedJob`: `posting: JobPosting | None = None`.
- Yeni liste görünümü `SavedJobView`: `SavedJob` alanları (`id` ve `source` dahil), `posting` yerine `has_posting: bool`.
- `SavedJobsView`: `jobs: list[SavedJobView]` ve `counts`.
- `SavedJobs` kasadaki biçim olarak kalır. Eski kayıtlarda `posting` yoktur, `None` olur; veri göçü gerekmez.

**2. `app/services/vault/service.py`**
- `mark_job`: `posting = job.posting or (old.posting if old else None)`. "Başvurdum" işaretlemek gereksinimleri silmemeli.
- Kaydederken `posting.not_counted` boşaltılır: `job.posting.model_copy(update={"not_counted": []})`. Koşul değildir, saklanması gerekmez.
- Yeni `load_job(user_id, job_id) -> SavedJob`; yoksa `SavedJobNotFoundError`.

**3. `app/core/vault/base.py`:** `SavedJobNotFoundError` (`saved_job_not_found`, 404) ve `PostingMissingError` (`posting_missing`, 409).

**4. `app/api/routes/vault.py`:** GET, PUT ve DELETE `/jobs` yanıtları `SavedJobsView` olur. Yeni uç `GET /api/v1/vault/jobs/{job_id}`: tek kayıt, `posting` dahil, `Cache-Control: no-store`.

**5. Sözleşme:** `saved-job-write.v1` → `v2`. `examples/saved-job-write.ok.json` içine `posting`. `test_saved_job_contract.py`, `test_saved_jobs_f3*.py`, `test_vault*` güncellenir.

**6.** Veri kopyası (`/users/me/export`) `SavedJob` kullandığı için `posting` kendiliğinden girer; testle doğrula. `docs/hukuki-uyum.md` içindeki kayıtlı ilan maddesine gereksinimlerin de saklandığını ekle.

### Kabul
- [ ] Eklenti gövdesiyle kaydet → `has_posting: true`.
- [ ] Sonra yalnız `status: applied` gönder → gereksinimler ve analiz durur.
- [ ] Aramadan kaydedilen kart → `has_posting: false`.
- [ ] `posting` alanı olmayan eski kasa kaydı açılır.
- [ ] Başka kullanıcının `job_id` değeri 404 verir.
- [ ] Kasadaki açılmış kayıtta ve loglarda ilan metni yoktur.

---

## G3. Kayıtlı ilandan CV üretimi, 65 kilidinin kalkması (R8)

### Yapılacaklar
**1. Yeni rota `app/api/routes/match_saved.py`** (kalıp: `match_mine.py`; `router.py` içine eklenir). `match.py` kasaya dokunmaz, öyle kalsın.
```python
@router.post("/optimize-saved", response_model=OptimizeResponse,
             dependencies=[Depends(require_quota)])
async def optimize_saved(body: OptimizeSavedRequest, ...) -> OptimizeResponse:
    cv = await vault.load_cv(user.id)                      # 404 saved_cv_not_found
    job = await vault.load_job(user.id, body.job_id)       # 404 saved_job_not_found
    if job.posting is None:
        raise PostingMissingError("The saved posting has no requirements.")   # 409
    company = (job.company or "")[:120] or None
    with masked_ai_failures():
        async with usage.track("match_optimize", user.id, crm_source="web") as meter:
            optimizer = build_match_optimizer(settings, MeteredLLMProvider(llm, meter), embeddings)
            with time_limit(settings.match_timeout_seconds):
                result = await optimizer.optimize(
                    cv, job.posting, company_name=company, language=body.language)
    response.headers["Cache-Control"] = "no-store"
    return result
```
`OptimizeSavedRequest`: `job_id` (`^[0-9a-f]{16}$`), `language` (`tr` | `en`, varsayılan `tr`), `extra="forbid"`. İstemciden skor alınmaz, motor yeniden hesaplar.

**2. Kilit.** `gate.py` her bant için `True` döner. `optimizer.py` içindeki `OptimizationLockedError` denetimi, kullanılmayan hata sınıfı ve `core/match/base.py` açıklaması temizlenir. `optimization_allowed` alanı yanıtta **kalır** ve hep `true` olur; Streamlit istemcisi ve `web/js/app.js` okuyor. 65 ve 80 eşikleri etiketler için aynen durur.

**3. `app/services/decision/messages.py`.** Bugünkü metinler yönlendirme yapıyor ("Bu ilana başvurmanızı önermiyoruz", "Başvurabilirsiniz", "kilidi açıldı", "şansınız artar"). Yeni metinler durum söyler, "sen" diye seslenir:

| Bant | TR | EN |
|---|---|---|
| Kırmızı | "Uyum skorun %{score}. İlandaki şu zorunlu koşullar CV'nde görünmüyor: {missing}. {deneyim} Eksik beceriler CV'ne eklenmez; CV'nde olanlar bu ilana göre öne çıkarılabilir. Başvurup başvurmamak senin kararın." | "Your fit score is {score}%. These required criteria do not appear in your CV: {missing}. {experience} Missing skills are never added to your CV; what is already there can be brought forward for this posting. Whether to apply is your decision." |
| Sarı | "Uyum skorun %{score}. İlandaki şu zorunlu koşullar CV'nde görünmüyor: {missing}. {deneyim} Başvurup başvurmamak senin kararın." Eksik ve deneyim açığı yoksa: "Geliştirebileceğin alanlar: {improvable}." | "Your fit score is {score}%. These required criteria do not appear in your CV: {missing}. {experience} Whether to apply is your decision." / "Areas you can improve: {improvable}." |
| Yeşil | "Uyum skorun %{score}. İlandaki koşulların çoğu CV'nde görünüyor." Varsa: "Sende varsa CV'nde gösterebileceğin beceriler: {improvable}." ve "CV'nde görünmeyen zorunlu koşullar: {missing}." | "Your fit score is {score}%. Most of the posting's criteria appear in your CV." / "Skills you can show if you have them: {improvable}." / "Required criteria not in your CV: {missing}." |

Boş liste cümlesi hiç yazılmaz. `_shortfall`, `_unchecked`, `_tentative` cümleleri de "sen" diline çevrilir, anlamları değişmez. `uplift/messages.py` metinlerini de "başvur", "şans" ve "siz" için gözden geçir.

**4.** Testler: `test_match_services.py`, `test_match_api.py`, `test_decision_messages.py`, `test_decision_borderline.py`, `test_decision_engine.py`, `test_frontend_match*.py`, `test_frontend_contract.py`, `test_frontend_traffic.py`. Kilit testleri "düşük skorda da üretilir" testine dönüşür.

### Kabul
- [ ] 65 altı skorda `/match/optimize` ve `/match/optimize-saved` 200 döner.
- [ ] 404 (CV yok, ilan yok), 409 ve 429 durumlarında model çağrılmaz.
- [ ] Üretilen CV'de özgün CV'de olmayan beceri, kurum ya da sayı yoktur (mevcut uydurma testleri düşük skorlu ilanla da koşar).
- [ ] Hiçbir karar metninde "öneriyoruz", "başvurabilirsin", "şansın", "kilit" ve İngilizce karşılıkları yoktur.
- [ ] `usage_logs` kaydı `match_optimize` olarak oluşur.

---

## G4. Profil: tam CV ve Skill Set (R12, R14, R15)

Yeni veri modeli gerekmez. Hazır parçalar: `/cv/parse`, `/vault/cv`, `cvedit.js`, `editor.js`, `wizard.js`.

### Yapılacaklar
**1. Tek kaynak kayıtlı CV.** Panel açılınca `/vault/cv` yüklenir ve yalnız bellekte tutulur. Arama, analiz ve CV üretimi bunu kullanır. Her düzenleme "Kaydet" ile `/vault/cv` ucuna yazılır; "yalnız ekranda" bir hâl kalmaz.

**2. PDF akışı:** yükle → `/cv/parse` → düzenleme ekranı → "Kaydet". PDF sunucuda saklanmaz. Kaydedilmeden sayfadan çıkılırsa uyarı ver.

**3. Yeni modül `web/js/skills.js` (Skill Set).** Saf fonksiyonlar ve çizim ayrı:

| Fonksiyon | Davranış |
|---|---|
| `addSkill(cv, ad)` | `skills.technical_skills` sonuna ekler, **ayrıca** `skills.user_attested` listesine ekler. Boşluk sadeleşir, büyük/küçük harf farkıyla tekrar eklenmez. En çok 100 beceri, beceri başına 100 karakter |
| `removeSkill(cv, ad)` | İki listeden ve varsa beceri gruplarından çıkarır |
| `addLanguage(cv, ad, seviye)` | `languages` ve `user_attested_languages`. Seviye A1–C2 zorunlu |
| `removeLanguage(cv, ad)` | İki listeden çıkarır |

Aynı kurallar `flow.js` (`confirmSkills`, `confirmLanguages`) ve `cvedit.js` (`buildCv`, `confirmedStillListed`) içinde var; kopyalamak yerine ortak fonksiyonu kullan.

**4. `user_attested` ekranda görünmez, ama kaldırılmaz.** `app.js` → `cvSummary` içindeki `attested` rengi, başlığı ve "{n} senin onayladığın" satırı kalkar. Liste arka planda durur, çünkü CV üretimi bu becerileri listeler ama haklarında **yaşanmamış iş deneyimi cümlesi yazmaz**. Bu koruma silinirse 4 numaralı kural bozulur.

**5. Kanıt bankası akıştan çıkar.** `evidenceCard`, `bankCard` ve profil sayfasındaki yerleri kalkar. `VaultService.save_cv` aynı işlemde eski `evidence` kaydını siler, kullanılmayan kişisel veri kalmasın. Uçların silinmesi G9'da.

**6. Rıza metinleri (`web/js/i18n.js`).** Bugün "CV'n yalnız 'CV'mi hesabımda sakla' düğmesine basarsan saklanır" yazıyor; artık doğru değil. Güncellenecek anahtarlar: `consentBody`, `consentX2`, `kvkk2`, `kvkk3`, `kvkk6`, `aboutP2`, `vault*`, `planF4`. İçermesi gerekenler: ad ve iletişim dahil tam CV'nin şifreli saklandığı; amacı (skor, arama, CV üretimi); kayıtlı ilanların gereksinimlerinin saklandığı; PDF'in ve ilan metninin saklanmadığı; silme ve geri alma yolu; şifre anahtarının sunucuyu işletende olduğu; OpenAI'ye (ABD) aktarım. `app/core/config.py` → `DEFAULT_PRIVACY_POLICY_VERSION` artırılır, herkesten yeniden onay istenir.
> **Hukuki kontrol gerekir.** Metni taslak olarak yaz, PR'da işaretle. Yayından önce Yusuf onaylatacak.

**7. CV'sini saklatmak istemeyen aday:** mülakat çalışması ve kayıtlı listesi açıktır. Arama, skor ve CV üretimi için CV gerekir; ekran nedenini yazar. Profilde "Kayıtlı CV'mi sil" düğmesi kalır.

### Kabul
- [ ] PDF yükle → düzenle → kaydet → çık → gir: CV yerinde.
- [ ] Skill Set'e "Power BI" ekle ve kaydet → Power BI isteyen ilanda koşul karşılanır, skor yükselir.
- [ ] Üretilen CV'de Power BI beceri listesinde bulunur, iş deneyimi cümlesinde bulunmaz.
- [ ] Elle eklenen beceri ekranda ötekilerle aynı görünür.
- [ ] Rıza geri alınınca `profile`, `jobs`, `alert`, `evidence` kayıtları silinir (`withdraw_consent`, bugün de böyle; testle koru).
- [ ] Tarayıcı deposunda CV yoktur.

---

## G5. Panel (R4–R7, R11, R16)

### Yeni dosyalar
| Dosya | İş |
|---|---|
| `web/js/panel.js` | Ana sayfa düzeni, arama, listeler, alt paneller |
| `web/js/menu.js` | Hamburger menü |
| `web/js/paste.js` | İlan metni yapıştırma |
| `web/js/tailor.js` | CV üretimi sonucu (`resultView` buraya taşınır) |
| `web/js/router.js` | Adres parçası (`#...`) → sayfa |

`app.js` zaten büyük; yeni ekran kodunu oraya ekleme, yalnız durum ve ağ çağrılarını bağla. Yeni modülleri (ve listede bugün eksik olan `saved.js`, `career.js`, `consent.js` dosyalarını) `sw.js` içindeki `SHELL` listesine ekle ve `VERSION` değerini artır.

### Düzen (genişlik ≥ 1100 px)
```
┌────┬───────────────────────────────────────────┬──────────────────────┐
│ ☰  │  [ Pozisyon veya alan ara …        ] [Ara]│ Kayıtlı ilanlar (5)  │
│    │  Çalışma şekli ▾  Deneyim ▾  Şehir [    ] │  İlan · %72 · Orta   │
│    │  İlan metni yapıştır                      │  İlan · analiz yok   │
│    ├───────────────────────────────────────────┤  (kaydırılır)        │
│    │  Arama sonuçları (en çok 15)              ├──────────────────────┤
│    │   Başlık · şirket · şehir    Çok Uyumlu   │ Başvurulan ilanlar(2)│
│    │   [İlana git] [Kaydet] [Gizle]            │  (kaydırılır)        │
├────┴─────────────────────┬─────────────────────┴──────────────────────┤
│ Mülakat çalış →          │ Skill Set'im →                             │
└──────────────────────────┴────────────────────────────────────────────┘
```
- `#app` bugün en çok 980 px. Panel sayfasında 1280 px'e çıkar, öteki sayfalar aynı kalır.
- Sağ sütun yaklaşık 340 px. Her liste en çok 320 px yüksekliğinde ve kendi içinde kayar; klavyeyle de kaydırılabilir (`tabindex="0"`, `role="region"`, başlığıyla adlandırılır).
- 1100 px altında tek sütun: arama, sonuçlar, kayıtlı, başvurulan, alt paneller.
- Renk, köşe ve gölge için `app.css` başındaki mevcut değişkenler kullanılır. Açık ve koyu tema birlikte denenir.

### Menü (`menu.js`)
Sıra: Panel · Profil · Kayıtlı ilanlar · Başvurulan ilanlar · Mülakatlar · Skill Set · Paketler · Biz kimiz · Nasıl kullanılır? · TR / EN · Açık / koyu · Çıkış yap.
- Düğme: `aria-expanded`, `aria-controls`, `aria-label` ("Menüyü aç" / "Menüyü kapat").
- Açılınca odak ilk öğeye gider ve menüde kalır; `Esc`, dışarı tıklama ve seçim kapatır; kapanınca odak düğmeye döner.
- Rıza verilmemiş oturumda yalnız Profil, dil, tema ve çıkış açıktır.

### Adresler (`router.js`)
| Adres | Sayfa | | Adres | Sayfa |
|---|---|---|---|---|
| `#` (boş) | Panel | | `#mulakat` | Mülakatlar |
| `#kayitli` | Kayıtlı ilanlar | | `#skill-set` | Skill Set |
| `#kayitli/<id>` | İlan ayrıntısı | | `#profil` | Profil |
| `#basvurulan` | Başvurulanlar | | `#paketler` | Paketler |
| `#ilan-yapistir` | Metin yapıştır | | `#biz-kimiz` | Biz kimiz |
| `#nasil-kullanilir` | Tutorial (yeniden) | | | |

Eski `#kayitli-ilanlar` adresi `#kayitli` sayfasına gider. Geri ve ileri tuşları çalışır. Bilinmeyen adres paneli açar. Bugünkü `savedOpen`, `jobsOpen`, `profileOpen` gibi bayrakların yerini tek `route` değeri alır.

### Arama
`POST /api/v1/jobs/search`, gövdede kayıtlı CV gider.

| Ekran | Alan | Seçenekler |
|---|---|---|
| Pozisyon veya alan | `focus` | serbest metin, en çok 100 karakter |
| Çalışma şekli | `work_mode` | `any`, `remote`, `hybrid`, `onsite` |
| Deneyim | `level` | `any`, `intern`, `new_grad`, `junior`, `mid`, `senior` |
| Şehir | `location` | serbest metin, en çok 100 karakter |
| (görünmez) | `posted_within_days` | 30 |
| (görünmez) | `limit` | 15 |

- Enter ve "Ara" aynı işi yapar. Sayfa açılınca kendiliğinden arama yapılmaz, her arama kota harcar.
- Arama uzun sürebilir (istek sınırı 240 sn). Beklerken panelin kalanı kullanılabilir; ikinci arama düğmesi kapalıdır.
- Boş `focus` geçerlidir: CV'deki unvan ve beceriler kullanılır.

**Sonuç kartı:** başlık, şirket, yer, çalışma şekli, tarih, etiket (`compatInfo`), "İlana git" (yeni sekme, `noopener noreferrer`), "Kaydet" / "Kaydedildi", "Gizle" ve "Geri al".
- Etiketin altında: "Başlık ve özetten hızlı bir ipucu, skor değildir. Uyum skoru için ilanı eklentide aç."
- Kariyer.net ilanında etiket yoktur: "Detaylı analiz için eklentiyi kullan."
- **"Analiz et" düğmesi kalkar:** yalnız kısa özeti puanlıyor, sonucu gerçek ilanın skoruyla çelişebilir.
- `link_status: unknown` ise "Bağlantı kontrol edilemedi."

### Kayıtlı ve başvurulan ilanlar
- Kaynak: `GET /vault/jobs`. `liked` → kayıtlı, `applied` → başvurulan, `hidden` → yalnız "Kayıtlı ilanlar" sayfasının altındaki "Gizlediklerin (n)".
- **Kayıtlı sırası:** skor azalan, eşitlikte yeni analiz önce, skorsuzlar sonda (`saved.sortSaved`). **Başvurulan sırası:** `applied_at` yeniden eskiye.
- **Etiket yalnız `analysis` varsa** gösterilir: 80 ve üstü "İyi eşleşme", 65–79 "Orta eşleşme", 65 altı "Zayıf eşleşme". `analysis` yoksa "Henüz analiz edilmedi". Eski arama kartlarındaki `score` alanı tahmindir, gösterilmez.
- Kart: başlık, şirket, skor, etiket. Tıklayınca `#kayitli/<id>`.
- Listeyi, pencere yeniden öne gelince (`visibilitychange`) tazele. Eklentide kaydedilen ilan sayfa yenilenmeden görünsün; en sık 15 saniyede bir.

**Ayrıntı sayfası** (`GET /vault/jobs/{id}`): başlık, şirket, site, skor ve zorunlu cümle; "Skoru düşürenler" tablosu; karşılanan kriterler; **skora girmeyen koşullar** (`posting.soft_skills`, `posting.other_requirements`); "İlana git"; "Bu ilana özel CV üret"; "Başvurdum" / "Başvurmadım, geri al"; "Kaldır".
Gereksinim etiketleri değişmez: "Kanıt var" · "Benzer beceri var · en yakın: X" · "Dil var, seviye yazmıyor" · "Kanıt yok". Bunlar tek tek koşulları, İyi / Orta / Zayıf ise ilanın bütününü anlatır.

### CV üretimi düğmesi ve sonucu
| Durum | Görünen |
|---|---|
| `has_posting` ve kayıtlı CV var | Düğme açık. Yanında dil: Türkçe / İngilizce |
| `has_posting: false` | Düğme yok. "Önce ilanı aç, eklentide uyumuna bakıp kaydet." + İlana git |
| Kayıtlı CV yok | "Önce CV'ni kaydet." + Profil |
| Üretiliyor | "CV'n bu ilana göre hazırlanıyor…" Düğme kapalı (istek sınırı 200 sn) |
| `optimized` | Önceki ve yeni skor, zorunlu cümle, öne çıkarılanlar, CV önizlemesi, ön yazı ve "Kopyala", "PDF indir" |
| `unchanged` | "CV'nde yeniden yazılacak bir bölüm bulunmadı." + PDF indir |
| `fallback` | "Güvenli bir düzenleme üretilemedi, CV'n olduğu gibi duruyor." + sunucunun uyarısı + PDF indir |

- Skor 65 altındaysa düğmenin yanında: "Eksik beceriler CV'ne eklenmez, yalnız CV'nde olanlar bu ilana göre öne çıkarılır."
- Yeni skor eskisinden yüksek değilse olduğu gibi göster, gizleme.
- Sonuç saklanmaz: "Bu CV hesabında saklanmaz. Sayfadan ayrılmadan indir."
- PDF `/cv/render` ile, üretilen `outcome.cv` gönderilerek alınır.

### İlan metni yapıştır (`#ilan-yapistir`)
1. Alanlar: ilan metni (zorunlu; boşluklar sadeleşince 300–15.000 karakter), ilan bağlantısı (isteğe bağlı, yalnız `https://`), şirket (isteğe bağlı).
2. "Uyumu gör" → `POST /match/analyze-mine`, `source_domain: "web"`. Metin satırlarıyla gönderilir.
3. Sonuç, ayrıntı sayfasıyla aynı bileşenle çizilir; `unscored_requirements` ve `not_counted` da gösterilir.
4. Bağlantı varsa "İlanı kaydet" açık; gövde eklentininkiyle aynıdır (7.3). Bağlantı yoksa: "Kaydetmek için ilan bağlantısını ekle."
5. Kaydetmeden de CV üretilebilir: mevcut `POST /match/optimize`, gövdede kayıtlı CV ve yanıttaki `posting`.

### Öteki sayfalar
- **Profil:** hesap, CV'm (düzenle, PDF ile yenile, sil), iş arama durumu (`career.js`), **ilan uyarısı** (`alertCard`; bugün ilan ekranında, menüde yeri olmadığı için buraya taşınır), kullanım, şifre, izinler, veri kopyası, hesap silme.
- **Paketler:** mevcut `plansView`. Fiyat yok, "Pro hazırlanıyor". Ödeme düğmesi eklenmez.
- **Mülakat:** mevcut `interviewPage`. Kayıtlı ilanın eksiklerinden mülakat konusuna kısayol (`shortcuts`) ayrıntı sayfasında kalır.
- **Biz kimiz:** mevcut `aboutView`. Site ekibinin metni gelince onunla eşitlenir.
- Eski üç adımlı ekran (CV → ilan → sonuç) ve `stepsBar` kalkar.

### Kabul
- [ ] 1440, 1024 ve 375 px'te yatay kaydırma yok.
- [ ] Her listede boş, yükleniyor ve hata durumu var.
- [ ] Arama → Kaydet → sağdaki listede anında görünür. Gizle → Geri al çalışır.
- [ ] Başvurdum → ilan alt listeye geçer; geri alınca kayıtlılara döner, gereksinimleri durur.
- [ ] Yapıştırılan ilan: skor → kaydet → CV üret → PDF.
- [ ] Klavyeyle bütün panel kullanılabilir, odak görünür.
- [ ] TR ve EN metinler eksiksiz (`test_both_languages_have_the_same_texts`; yeni modüllerin `TEXT` nesneleri için aynı denetim).
- [ ] Skor görünen her bölümde zorunlu cümle var.

---

## G6. Eklenti (R9, R17)

### Yapılacaklar
1. `src/lib/api/schema.ts`: `schema_version: z.literal(2)` ve katı `posting` şeması (7.2). G1 ile **aynı anda** birleşir.
2. `src/lib/api/client.ts`: `evidence_not_found` yerine `saved_cv_not_found`.
3. `src/lib/ui/copy.ts`: "Önce web'de kanıt bankanı onayla." → **"Önce panelde CV'ni kaydet."** `ErrorView.tsx` içindeki `WEB_BAGLANTISI_KODLARI` kümesi de güncellenir.
4. `src/lib/kayit/govde.ts`: gövdeye `posting: yanit.posting`.
5. `KaydetDugmesi.tsx`: bağlantı `${getWebUrl()}/#kayitli` olur (bugün `getEngineUrl()` kullanıyor).
6. `src/lib/auth/session.ts`: `DEFAULT_WEB_URL` bugün `http://localhost:8501`, yani eski Streamlit adresi; "Web'de aç" bağlantıları yanlış yere gidiyor. `http://localhost:8000` yap, G8 ile birlikte `http://localhost:8000/panel` olur. `WXT_WEB_URL` ayarını `extension/.env.example` dosyasına da ekle (bugün orada yok).
7. `KAYIT_METNI.goruntuNotu`: "Skor, kaydettiğin anki analizle saklanır. İlanın gereksinimleri saklanır, tam metni saklanmaz."
8. Okuma katmanları, izinler ve "Uyumu gör" düğmesi değişmez.
9. **Elle kurulum paketi.** `npm --prefix extension run zip` çıktısı `web/downloads/hirelign-eklenti.zip` adıyla sunulur. Kopyalamayı yapan küçük bir betik ekle (`scripts/publish_extension.py`). ZIP commit edilmez (`.gitignore`). `app/web.py` bu tek dosyayı `/panel/downloads/hirelign-eklenti.zip` adresinde sunar; dosya yoksa 404.
   - `WXT_ENGINE_URL` pakete derleme anında gömülür. Yerel adresle derlenen paket yalnız o bilgisayarda işe yarar.
   - `WXT_EXTENSION_PUBLIC_KEY` dolu olmalı; yoksa kimlik değişir ve CORS engeller.
   - Elle kurulan eklenti kendini güncellemez.

### Kabul
- [ ] `npm test`, `typecheck`, `lint`, `test:e2e` geçer.
- [ ] Sahte motorla uçtan uca: ilan aç → skor → kaydet → gövdede `posting` var, ilan metni ve kanıt cümlesi yok.
- [ ] Eski sürüm yanıtı (`schema_version: 1`) gelirse panel çökmez, "Sonuç okunamadı. Tekrar dene." yazar.
- [ ] Gerçek Chrome'da ZIP'ten kurulum yapılır, kimlik doğrudur, giriş çalışır.

---

## G7. Tutorial (R3, R17)

### Motor
1. Göç `migrations/versions/013_onboarding.py`, `down_revision = "012"`: `users.onboarding_done_at`, saat dilimli tarih, boş olabilir. Kalıp: `010_career_status.py`. `app/db/models.py` güncellenir. Sütun adı `app/db/audit.py` yasak kelimelerine takılmaz.
2. `PUT /api/v1/users/me/onboarding` → `{"done_at": "..."}`. Gövdesizdir. İlk tarih korunur, ikinci çağrı değiştirmez. Kalıp: `set_my_career`. Rıza gerekmez.
3. `ExportedAccount` içine `onboarding_done_at`; böylece `GET /users/me` ve veri kopyası taşır.

### Web: `web/js/onboarding.js`
Rıza verildikten sonra `onboarding_done_at` boşsa açılır. Üstte "Adım 1 / 3" ve ilerleme çizgisi.

| Adım | İçerik | Devam koşulu |
|---|---|---|
| **1 Profilin** | İki kart: "CV'mi yükle" (PDF → düzenle → kaydet) ve "Elle gir" (`wizard.js` → kaydet) | Kayıtlı CV var |
| **2 Eklenti** | Aşağıdaki kurulum adımları, her birinde görsel | "Kurdum" ya da "Sonra kurarım" |
| **3 Panel** | Altı kısa kart: arama, kayıtlı ilanlar, başvurulan ilanlar, ilana özel CV, mülakat, Skill Set | "Panele geç" → `PUT onboarding` |

**2. adımın metni (elle kurulum):**
1. "Eklentiyi indir." [ZIP indir]
2. "İndirdiğin dosyayı bir klasöre çıkar. Bu klasörü silme, eklenti oradan çalışır."
3. "Chrome'da `chrome://extensions` adresini aç." [Adresi kopyala] (Chrome bu adrese bağlantıyla gitmeye izin vermez.)
4. "Sağ üstten Geliştirici modu'nu aç."
5. "Paketlenmemiş öğe yükle'ye bas, çıkardığın klasörü seç."
6. "Yapboz simgesine bas, Hirelign'ı sabitle."
7. "Bir ilan aç, Hirelign simgesine bas ve aynı hesabınla giriş yap."

- ZIP yoksa düğme yerine: "Eklenti dosyası bu sunucuda henüz yok." "Sonra kurarım" her zaman açıktır.
- Telefonda ve Chrome dışı tarayıcıda: "Eklenti bilgisayarda Chrome ile çalışır. Telefonda ilan metnini yapıştırarak uyumuna bakabilirsin."
- Yarıda bırakan aday, kayıtlı CV'si varsa 2. adımdan başlar. Eski kullanıcı da tutorialı bir kez görür.
- "Sonra kurarım" diyene panelde kapatılabilir hatırlatma: "Uyum skoru için eklentiyi kur ya da ilan metnini yapıştır."
- Menüdeki "Nasıl kullanılır?" 2. ve 3. adımı yeniden açar, tarihi değiştirmez.
- Görseller kurgusal veriyle çekilir, kişisel bilgi içermez.

### Kabul
- [ ] Tamamlayan kullanıcı başka tarayıcıda girince tutorialı görmez.
- [ ] CV kaydetmeden 2. adıma geçilemez.
- [ ] `PUT onboarding` başarısız olursa panel yine açılır, sonraki girişte yeniden denenir.
- [ ] Göç yukarı ve aşağı çalışır.

---

## G8. Adresler: site `/`, uygulama `/panel/` (R1, R2)

**Sınır:** bu adım yalnız adresleri kurar. Site sayfaları depoya G10.1'de yerleşir; o zamana kadar `/` adresinde mevcut `site/` görünür. Sayfaların metnine ve tasarımına burada dokunma.

### Yapılacaklar
**1. `app/web.py`**
- Uygulama: `/panel/` (`/panel` → yönlendirme), `/panel/sw.js`, `/panel/manifest.webmanifest`, `/panel/css`, `/panel/js`, `/panel/icons`. Bugünkü gibi tek tek sunulur; `web/` klasörünü toptan açma, içinde testler var.
- Site: kökteki her `*.html` için bir rota (`/`, `/hakkimizda.html`, …) ve yalnız `css`, `js`, `assets` klasörleri. **`/` adresine toptan bağlama yapma:** `site/docs`, API belgesi olan `/docs` ile çakışır ve API'nin 404 yanıtları bozulur. Ayrılmış adlar: `api`, `health`, `docs`, `redoc`, `openapi.json`, `panel`, `tanitim`, `sw.js`.
- `/tanitim/...` → `/...` yönlendirmesi.
- `/?reset=...` → `/panel/?reset=...` yönlendirmesi (daha önce gönderilmiş e-postalar).

**2. `web/` içindeki kök adresler:** `index.html` (`/css/app.css`, `/js/app.js`, `/icons`, manifest), `manifest.webmanifest` (`start_url`, `scope`, ikonlar), `sw.js` (`SHELL` ve son çare sayfası), `app.js` içindeki `serviceWorker.register("/sw.js")`. API çağrıları `/api/v1/...` olarak kalır.

**3. Eski servis çalışanı.** Daha önce kurulmuş `/sw.js` bütün siteyi kapsıyor. Ağ varken sayfayı ağdan alır, ama **çevrimdışında `/` adresinde eski uygulamayı gösterir**. `/sw.js` kendini kaldıran dosyaya dönüşür:
```js
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(
  caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith("hirelign-shell-")).map((k) => caches.delete(k))))
    .then(() => self.registration.unregister())
));
```
Yeni çalışanın önbellek adı farklı bir önekle başlamalı (`hirelign-panel-v1`), yoksa eskisi onu da siler.

**4. E-postalar:** `app/services/identity/service.py` içindeki şifre bağlantısı `/panel/?reset=...` olur. Doğrulama bağlantısı API'dedir, değişmez; açılan sayfadaki "uygulamaya dön" bağlantısını denetle.

**5. Panelden siteye:** giriş ekranında "Ana sayfa" bağlantısı (`/`).

### Site ekibine iletilecekler
- Bağlantılar göreli olmalı. "Giriş yap" → `/panel/`. Sayfalar kökte, dosyalar yalnız `css/`, `js/`, `assets/` altında.
- Dışarıdan betik ya da yazı tipi yüklenmemeli; çerez yok.
- Yeni kararlarla **çelişen eski metinler kullanılmamalı:** "Skor 65'in altındaysa düzenleme kapalıdır", "Sen istemedikçe CV'n saklanmaz", "kanıt bankası".
- Skor örneği varsa zorunlu cümle yazılmalı.

### Kabul
- [ ] `/` site, `/panel/` uygulama, `/docs` API belgesi, bilinmeyen `/api/...` JSON 404.
- [ ] Eski sürümü açmış tarayıcıda eski önbellek silinir.
- [ ] Şifre sıfırlama hem yeni hem eski bağlantıyla çalışır.
- [ ] Panel, `/panel/` altında uygulama olarak kurulabilir.
- [ ] `tests/test_web_app.py` yeni adreslere göre güncellenmiştir.

---

## G9. Temizlik ve belgeler

1. Kanıt bankası uçları kalkar: `api/routes/evidence.py`, `evidence_removal.py`, `services/evidence/draft.py`, `VaultService` içindeki `*_evidence` fonksiyonları (`save_cv` içindeki silme hariç), `web/js/evidence.js`, ilgili testler ve hata kodları. Veri kopyasındaki `evidence` alanı kalkar.
2. **Silme:** `services/evidence/rows.py`, `bank.py` içindeki `bank_rows`, `approval.py` içindeki `bank_version`, `privacy.py` ve `schemas/evidence.py` içindeki `EvidenceRow`, `VERSION_PATTERN`. analyze-mine bunları kullanıyor. `evidence.js` içindeki `withdrawConsent` ve `setMarketing` `consent.js` dosyasına taşınır.
3. Göç dosyaları silinmez. `vault_items` tür listesindeki `evidence` kalır, eski veri tabanları açılabilsin.
4. `docs/frontend/api.md`, `docs/hukuki-uyum.md`, `README.md`, `extension/README.md` güncellenir. API belgesi yeniden üretilir.
5. CRM: `/match/optimize-saved` mevcut `opt` olayıyla gider. Yeni olay türü eklenmez, CRM bilinmeyen alanı reddeder.
6. Kullanılmayan metin anahtarları ve CSS temizlenir.

### Kabul
- [ ] `evidence_not_found` hiçbir yerde kalmamıştır.
- [ ] Bütün testler, lint ve tip denetimi temizdir.
- [ ] 9.2'deki elle deneme listesi baştan sona geçer.

---

## G10. Tanıtım sitesi ve CRM bağlantıları (R1, R19)

Tanıtım sitesi ve CRM senin bilgisayarında, bu depodan ayrı iki klasörde duruyor. Bu adım ikisini motora bağlar.

### Büyük resim
```
 Tarayıcı ──► http://localhost:8000  (motor)
                 /            tanıtım sitesi (site/ klasörü)
                 /panel/      uygulama
                 /api/v1/...  API  ◄── Chrome eklentisi
                    │
                    │  sunucudan sunucuya, X-Engine-Key ile
                    ▼
              http://127.0.0.1:8020  (CRM, ayrı program, ayrı veri tabanı)
                 /crm/        ekip ekranı (adaylar görmez)
```

| Bağlantı | Nasıl | Durum |
|---|---|---|
| Site → panel | Düz bağlantı: `/panel/` | G8 ile gelir |
| Panel → site | Düz bağlantı: `/` | G8 ile gelir |
| Motor → CRM (kullanım olayları) | Arka planda, `crm_outbox` sırasından | **Kod hazır**, yalnız ayar gerekir |
| Site formu → CRM | Motor üstünden iletim | **Yazılacak** (10.4) |
| CRM → motor | Yok. CRM motoru çağırmaz, panel CRM'i göstermez | |

**Kurallar**
- `ENGINE_KEY` yalnız iki sunucunun `.env` dosyasında durur. Siteye, `web/` içine, eklentiye ya da commit'e girmez.
- Tarayıcı CRM'e hiç doğrudan istek atmaz. CRM v6 başka adresten gelen tarayıcı isteğine izin vermez (denendi: ön istek 405 döner). Çözüm CRM'e CORS eklemek değil, 10.4'tür.
- CRM kodu bu depoya kopyalanmaz. CRM'in veri tabanına motor doğrudan yazmaz.
- CRM v6 yerel çalışma içindir, internete açılmaz.

### 10.1 Tanıtım sitesini yerleştir
1. Sitenin **yayına hazır hâlini** depodaki `site/` klasörüne koy. React, Vite gibi bir araçla yapıldıysa kaynak kodu değil, derleme çıktısını (`dist/` ya da `out/`) kopyala. Eski `site/` dosyalarını silmeden önce site ekibine sor.
2. Beklenen yapı:
```
site/
  index.html        → /
  paketler.html     → /paketler.html
  biz-kimiz.html    → /biz-kimiz.html
  sss.html          → /sss.html
  css/  js/  assets/
```
   Sayfa adları farklı olabilir; kökteki her `.html` sunulur. Dosya klasörleri `css`, `js`, `assets` dışındaysa ya siteyi buna uydur ya da G8'deki klasör listesine ekle. Uygulamanın dosyaları `/panel/` altında olduğu için `/css` ve `/js` çakışmaz.
3. Bağlantılar:

| Sitedeki öğe | Adres |
|---|---|
| Giriş yap, Ücretsiz başla | `/panel/` |
| Panele git | `/panel/` (oturum açıksa giriş sorulmaz) |
| Eklentiyi indir | `/panel/#nasil-kullanilir` |
| Paketler, Biz kimiz, SSS | Sitenin kendi sayfaları |
| İletişim formu | 10.4 |

4. Site G8 bitmeden denenecekse `http://localhost:8000/tanitim/` adresinde açılır; bugün uygulama `/` adresindedir.
5. Siteyi ayrı bir geliştirme sunucusunda (ör. `http://localhost:5500`) açarken `/panel/` bağlantısı çalışmaz. Son denemeyi hep `http://localhost:8000/` üstünden yap.
6. Eski sitedeki sayfalar yazı tiplerini `fonts.googleapis.com` adresinden çekiyor. Yeni sitede yazı tiplerini `assets/` içine koy; ziyaretçinin IP adresi üçüncü tarafa gitmesin.

### 10.2 CRM'i çalıştır
CRM v6 klasörünü bu deponun **yanına** koy, içine değil: `projeler/cookiez-project` ve `projeler/Hirelign-CRM-v6`.

1. Ortak anahtar üret. CRM en az 24 karakter ister:
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```
2. CRM klasöründe `.env.example` dosyasını `.env` olarak kopyala:
```
CRM_DATABASE_URL=
ENGINE_KEY=<ürettiğin anahtar>
CRM_SEED=0
```
   `CRM_DATABASE_URL` boşsa CRM kendi SQLite dosyasını kurar (`local_data/crm-v6.db`). `CRM_SEED=0` boş CRM açar; `1` ilk açılışta 800 yapay aday ekler. Bağlantıyı denerken `0` kullan.
3. `BASLAT.bat` dosyasını çalıştır (diğer sistemlerde sanal ortamda `python start.py`). `http://127.0.0.1:8020/crm/` açılır.
4. Ekip hesaplarının şifreleri ilk açılışta üretilir ve `local_data/demo.txt` dosyasına yazılır. Bu dosya paylaşılmaz.

### 10.3 Motoru CRM'e bağla
Bu deponun `.env` dosyasına:
```
CRM_BASE_URL=http://127.0.0.1:8020
ENGINE_KEY=<CRM'dekiyle aynı anahtar>
VAULT_KEY=<3.2'de ürettiğin anahtar>
CRM_SEND_OCCURRED_AT=false
```
- Üçü birden dolu değilse bağlantı kapalıdır, motor yine çalışır. Açılışta günlükte `crm_sender_on` ya da `crm_off reason=missing_...` yazar.
- `CRM_BASE_URL` sonuna `/api` ya da `/crm` ekleme.
- `CRM_SEND_OCCURRED_AT` **false kalır.** CRM v6 bu alanı 422 ile reddeder ve olay kaybolur.
- Göçler güncel olmalı (`alembic upgrade head`); olay sırası `crm_outbox` tablosundadır.

Demo sunucusu `.env` yerine ortam değişkeniyle de bağlanır, OpenAI anahtarı gerekmez:
```powershell
$env:CRM_BASE_URL="http://127.0.0.1:8020"; $env:ENGINE_KEY="<aynı anahtar>"; .venv\Scripts\python -m scripts.demo_server
```

**Hangi olay ne zaman gider**

| Adayın yaptığı | CRM ucu (`/api/v1/engine` altında) | Giden bilgi |
|---|---|---|
| İlk olay | `POST /candidate` | hesap kimliği (UUID), `Aday-` + kimliğin ilk 8 karakteri, pazarlama izni |
| Eklentide ya da yapıştırarak analiz (`analyze-mine`) | `POST /activity`, `kind: analysis` | skor, ilan başlığı, ana alan adı ya da `web`, istenen ve eksik beceri adları, süre, token |
| CV okuma | `POST /activity`, `cv` | başarı, süre, token |
| CV üretimi (`optimize`, `optimize-saved`) | `POST /activity`, `opt` | başarı, süre, token |
| Mülakat sorusu / geri bildirimi | `POST /activity`, `interview` / `feedback` | başarı, süre, token |
| İş arama durumu | `POST /career` | İş arıyorum, Başvurdum, Mülakattayım, İş buldum, Ara verdim |
| Pazarlama izni | `PUT /candidates/{uuid}/consent` | `allow` |
| Hesap silme | `DELETE /candidates/{uuid}` | yok |

**Hiç gitmeyenler:** ad, e-posta, CV, ilan metni, ilan adresi, kanıt cümlesi, üretilen CV.

**Bu işte bozulmaması gerekenler**
- **Eski `/match/analyze` ucu CRM'e olay göndermez.** Panel analizleri bu yüzden `analyze-mine` ile yapılmalı (G5). İlan arama ve ilan kaydetme de olay üretmez; ilan kartındaki "Başvurdum" işareti CRM'e gitmez, yalnız profildeki iş arama durumu gider.
- Yeni `optimize-saved` ucunda `usage.track(..., crm_source="web")` yazılı olmalı (G3). Unutulursa olay sessizce gitmez.
- G1'de `mine_flow.py` içindeki iki `meter.crm_summary = summarize(...)` satırı korunur; biri önbellekten dönen sonuç içindir.
- G4'te politika sürümü artınca herkes yeniden onay verene kadar olay gitmez. Bekleyen olaylar da atılır. Bu beklenen davranıştır.
- Yeni olay türü ya da alan eklenmez. CRM bilinmeyen alanı 422 ile reddeder.

**CRM'in yanıtlarına göre motorun davranışı**

| Yanıt | Motor |
|---|---|
| 2xx | Olayı sıradan siler |
| Bağlantı yok, 5xx, 429 | Artan aralıkla yeniden dener (2 sn'den 6 saate, en çok 12 deneme) |
| 401, 403 | Anahtar yanlış. Günlükte `crm_key_rejected`. Olaylar bekler |
| 404 | Adayı yeniden kaydedip olayı bir kez daha gönderir |
| 409, 422 | Olayı atar. Günlükte `crm_event_dropped`. Kod hatası demektir, incele |

CRM kapalıyken analiz ve panel aynen çalışır.

### 10.4 Site formunu CRM'e ulaştır
CRM'in iki form ucu var: `POST /api/v1/contact` (Gelen kutusu) ve `POST /api/v1/reviews` (CV talepleri). Tarayıcı bunlara ulaşamadığı için motora küçük bir iletici eklenir.

**Motor: yeni rota `app/api/routes/site_forms.py`**
- `POST /api/v1/site/contact` → CRM `/api/v1/contact`. CV inceleme formu istenirse aynı kalıpla `POST /api/v1/site/reviews`.
- Oturum gerekmez. Gövde CRM'in `Form` şemasıyla aynıdır:

| Alan | Kural |
|---|---|
| `name` | 2–80 karakter |
| `email` | 5–150 karakter, e-posta biçimi |
| `title` | 2–110 karakter |
| `body` | 5–1400 karakter |
| `privacy` | `true` zorunlu |
| `allow` | kampanya izni, varsayılan `false` |
| `website` | gizli tuzak alan, boş olmalı |

- `extra="forbid"`. `website` doluysa 422 döner, CRM'e gitmez.
- Gönderim için `UrllibCrmTransport` kullanılır (`app/services/crm/client.py`); zaman aşımı ayardan gelir.
- Hız sınırı motorda, IP başına: `app/core/ratelimit.py` içindeki `RateLimiter` ile dakikada 5. CRM'in dakikada 15 sınırı bütün ziyaretçiler için ortak olur, çünkü hepsi motordan geliyor görünür.
- Form **sıraya alınmaz ve motorda saklanmaz.** CRM'e ulaşılamazsa ziyaretçi hatayı görür ve yeniden dener.
- Günlüğe ad, e-posta ve mesaj yazılmaz.
- Başarılı yanıt: 201 `{"receipt": "..."}`. CRM'in `candidate_id` değeri tarayıcıya verilmez.

| Durum | Yanıt |
|---|---|
| Alan hatası | 422 `request_validation_error` |
| Çok istek (motor ya da CRM) | 429 `rate_limited` |
| CRM ayarlı değil ya da ulaşılamıyor | 503 `contact_unavailable` (yeni kod) |

**Sitedeki form (sitenin kendi betiğinde)**
```js
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  data.privacy = form.elements.privacy.checked;
  data.allow = form.elements.allow.checked;
  button.disabled = true;
  try {
    const answer = await fetch("/api/v1/site/contact", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    output.textContent = answer.ok
      ? "Mesajını aldık. Kayıt numaran: " + (await answer.json()).receipt
      : answer.status === 429
        ? "Çok fazla istek geldi. Bir dakika sonra tekrar dene."
        : answer.status === 422
          ? "Alanları ve onay kutusunu kontrol et."
          : "Mesajın gönderilemedi. Biraz sonra tekrar dene.";
    if (answer.ok) form.reset();
  } catch {
    output.textContent = "Bağlantı kurulamadı. Tekrar dene.";
  } finally {
    button.disabled = false;
  }
});
```
- Onay kutuları işaretsiz gelir. Biri zorunlu bilgilendirme, öteki isteğe bağlı kampanya izni.
- Bilgilendirme metni, ad, e-posta ve mesajın yanıt vermek için CRM'de tutulduğunu söyler. **Hukuki kontrol listesine girer.**
- Forma CV eklenmez.
- Formu dolduran kişi CRM'de ayrı bir kayıt olur. Panel hesabıyla e-posta üzerinden **birleştirilmez**. Hesap silmek bu form kaydını silmez; silme talebi CRM'den elle yapılır ve bilgilendirme metninde yazar.

### 10.5 Bağlantıyı dene
CRM'i `CRM_SEED=0` ile, motoru demo sunucusuyla aç.

| # | Yap | Beklenen |
|---|---|---|
| 1 | Motoru aç | Günlükte `crm_sender_on` |
| 2 | Panele gir, onayları ver, iş arama durumunu "İş arıyorum" yap | CRM'de `Aday-xxxxxxxx` ve beyanı görünür (yaklaşık 5 sn) |
| 3 | CV yükle | CRM'de `cv` olayı, kaynak `web` |
| 4 | İlan yapıştırıp analiz et | `analysis` olayı: skor, ilan başlığı, beceriler |
| 5 | CRM'i kapat, iş arama durumunu değiştir, CRM'i aç | Panel hiç takılmaz, beyan sonradan CRM'e düşer |
| 6 | Pazarlama iznini aç, sonra kapat | CRM'de izin değişir |
| 7 | Siteden form gönder | CRM Gelen kutusunda mesaj |
| 8 | CRM kapalıyken form gönder | Sitede anlaşılır hata |
| 9 | Panelde hesabı sil | Aday CRM'den silinir, form kaydı kalır |
| 10 | CRM'de aday kaydını aç | Gerçek ad, e-posta, CV ya da ilan metni yok |

> 1, 2, 3, 5 ve 9 ile izin açma, 21.12.2026'da CRM v6'nın geçici bir kopyasıyla denendi ve çalıştı. Analiz olayının gövdesi de CRM'e doğrudan gönderildi ve kabul edildi. Form ileticisi, panel ve yeni site henüz yazılmadığı için 4, 7 ve 8 senin denemene kaldı.

**Sorun çıkarsa**

| Belirti | Neden |
|---|---|
| `crm_off reason=missing_...` | Yazan ayar boş |
| `crm_key_rejected status=403` | Anahtarlar farklı, 24 karakterden kısa ya da CRM `.env` değişince yeniden başlatılmadı |
| `retried=1` sürekli artıyor | CRM kapalı, port ya da `CRM_BASE_URL` yanlış |
| Aday hiç görünmüyor | Rıza verilmemiş ya da henüz olay yok |
| CRM'de yüzlerce yapay aday var | `CRM_SEED=1` ile açılmış |
| Kayıtlar CRM'de görünmüyor | CRM ekranındaki dönem ve veri türü filtresini "Tüm kayıtlar" yap |

### 10.6 Ortak PostgreSQL'e geçiş (şimdi gerekmez)
Yerel çalışma ayrı SQLite dosyalarıyla yapılır. Ortak test sunucusuna geçerken:
1. Önce bu depoda `alembic upgrade head`: 012 göçü CRM'in `hirelign_crm` şemasını kurar. CRM paketindeki `009_crm.py` **ayrıca çalıştırılmaz**.
2. CRM'de `CRM_DATABASE_URL=postgresql+asyncpg://...` (aynı veri tabanı, ayrı kullanıcı), `CRM_SEED=0`.
3. Motorda `ENVIRONMENT=production` ise `CRM_BASE_URL` `https://` olmak zorundadır.
4. Bu geçiş canlı PostgreSQL'de **henüz denenmedi**. İlk denemeyi boş bir kopyada yap.
5. Göçü geri almak CRM'in bütün verisini siler.

### Kabul
- [ ] 10.5'teki on adım geçer.
- [ ] Form ileticisinin testleri sahte CRM ile yazılır (`tests/crm_fake.py` içindeki `FakeCrmServer`; form uçları oraya eklenir): başarılı, tuzak alan, hız sınırı, CRM kapalı, günlükte kişisel veri yok.
- [ ] `ENGINE_KEY` ve `8020` ifadeleri `web/`, `site/` ve `extension/` içinde geçmez.
- [ ] CRM ayarları boşken bütün testler ve panel çalışır.

---

# 7. API sözleşmesi

Bütün uçlar `Authorization: Bearer <token>` ister (`/site/contact` hariç). Hata gövdesi: `{"error": "...", "code": "...", "request_id": "..."}`. Arayüz **`code`** alanına bakar. Mevcut uçların tamamı: `docs/frontend/api.md` ve `openapi.json`.

## 7.1 Değişiklik özeti
| Uç | Değişiklik | Adım |
|---|---|---|
| `POST /api/v1/match/analyze-mine` | Kayıtlı CV'yi okur, yanıt sürüm 2, `posting` eklendi | G1 |
| `GET /api/v1/vault/jobs` | `has_posting` eklendi | G2 |
| `PUT /api/v1/vault/jobs` | İsteğe bağlı `posting` | G2 |
| `GET /api/v1/vault/jobs/{job_id}` | **Yeni** | G2 |
| `POST /api/v1/match/optimize-saved` | **Yeni** | G3 |
| `POST /api/v1/match/optimize` | 65 altında da çalışır, `optimization_locked` kalkar | G3 |
| `PUT /api/v1/users/me/onboarding` | **Yeni** | G7 |
| `POST /api/v1/site/contact` | **Yeni**, oturumsuz form ileticisi | G10 |
| `GET /api/v1/users/me` | `onboarding_done_at` eklendi | G7 |
| `/api/v1/evidence/*` | Kalkar | G9 |

## 7.2 `POST /match/analyze-mine`
İstek (değişmedi):
```json
{ "job_text": "Veri Analisti\n\nAranan nitelikler\n- SQL\n- Power BI\n...", "source_domain": "kariyer.net", "language": "tr" }
```
Yanıt:
```json
{
  "schema_version": 2,
  "score": 62,
  "band": "red",
  "job": { "title": "Veri Analisti" },
  "requirements": [
    { "requirement": "Power BI", "kind": "mandatory", "type": "skill", "status": "missing",
      "closest": null, "similarity": 0.41, "evidence": null, "loss": 38 },
    { "requirement": "SQL", "kind": "mandatory", "type": "skill", "status": "matched",
      "closest": null, "similarity": 1.0, "evidence": "SQL ile haftalık satış raporu hazırladım.", "loss": 0 }
  ],
  "experience": { "required_years": null, "found_years": null, "verified": true, "multiplier": 1.0, "loss": 0 },
  "evidence_version": "0123456789abcdef",
  "cache_hit": false,
  "unscored_requirements": ["Takım çalışması"],
  "not_counted": [],
  "unscored_more_count": 0,
  "not_counted_more_count": 0,
  "posting": {
    "job_title": "Veri Analisti",
    "mandatory_skills": ["SQL", "Power BI"],
    "preferred_skills": [],
    "soft_skills": ["Takım çalışması"],
    "language_requirements": [],
    "other_requirements": [],
    "minimum_years_of_experience": null,
    "skill_alternatives": [],
    "field_of_study": null,
    "not_counted": []
  }
}
```
Sayılar yalnız biçimi gösterir; gerçek örneği motorla üret, elle yazma. `posting` alanlarının kesin kuralları: `app/schemas/job_posting.py`.

Hatalar: 403 `consent_required` · 404 `saved_cv_not_found` · 422 `request_validation_error`, `job_posting_not_a_job_posting`, `job_posting_no_requirements`, `scoring_no_requirements` · 429 `rate_limited` (`Retry-After`), `quota_exceeded` · 503 `llm_unavailable`, `vault_not_configured`.

## 7.3 `PUT /vault/jobs`
```json
{
  "url": "https://www.kariyer.net/is-ilani/ornek-veri-analisti-1234567",
  "title": "Veri Analisti",
  "company": "Örnek Lojistik A.Ş.",
  "analysis": {
    "analysis_version": 1,
    "score": 62,
    "requirements": [ { "requirement": "Power BI", "kind": "mandatory", "type": "skill", "status": "missing", "closest": null, "loss": 38 } ],
    "experience": { "required_years": null, "found_years": null, "loss": 0 }
  },
  "posting": { "job_title": "Veri Analisti", "mandatory_skills": ["SQL", "Power BI"] }
}
```
- `status` gönderilmezse eskisi korunur, yeni kayıt `liked` olur.
- Motor, skorun gereksinim durumlarıyla tutarlı olduğunu denetler. Satırları eksik göndermek 422 verir; analiz yanıtındaki **bütün** satırları gönder (yukarıdaki örnek kısaltılmıştır).
- `similarity`, `evidence` ve ilan metni gönderilmez, `extra="forbid"` reddeder.

## 7.4 `GET /vault/jobs/{job_id}`
`SavedJob`: `id`, `url`, `source`, `title`, `company`, `place`, `score`, `color_code`, `status`, `analysis`, `posting`, `saved_at`, `applied_at`. Yoksa 404 `saved_job_not_found`.

## 7.5 `POST /match/optimize-saved`
```json
{ "job_id": "0123456789abcdef", "language": "tr" }
```
Yanıt `/match/optimize` ile aynıdır: `decision` ve `outcome` (`cv`, `tailoring.status`, `tailoring.warning`, `baseline`, `uplift`, `cover_letter`). `uplift` ve ön yazı yalnız `optimized` durumunda gelir.
Hatalar: 403 · 404 `saved_cv_not_found`, `saved_job_not_found` · 409 `posting_missing` · 422 `scoring_no_requirements` · 429 `quota_exceeded` · 503.

## 7.6 `PUT /users/me/onboarding`
Gövde yok. Yanıt: `{ "done_at": "2026-12-22T09:00:00Z" }`.

---

# 8. Ekranlar ve metinler

Yeni metinler. Mevcut anahtarlar (`jobs.js`, `saved.js`, `i18n.js`) uygunsa yeniden kullanılır.

| Yer | TR | EN |
|---|---|---|
| Arama yer tutucu | Pozisyon veya alan ara | Search a role or field |
| Arama düğmesi | Ara | Search |
| Arama sürüyor | İlanlar aranıyor… Bu birkaç dakika sürebilir. | Searching postings… This can take a few minutes. |
| Arama başlangıç | Pozisyon yaz ya da boş bırak, CV'ne göre arayalım. | Type a role, or leave it empty to search by your CV. |
| Sonuç yok | Bu filtrelere uyan ilan bulamadık. Filtreleri genişletip tekrar dene. | No posting matched these filters. Widen them and try again. |
| CV gerekli | Arama ve uyum skoru için önce CV'ni kaydet. | Save your CV first to search and see your fit score. |
| Etiket notu | Başlık ve özetten hızlı bir ipucu, skor değildir. Uyum skoru için ilanı eklentide aç. | A quick hint from the title and summary, not a score. Open the posting in the extension for the fit score. |
| Kayıtlı boş | Henüz kayıtlı ilanın yok. Bir ilanı kaydedince burada görünür. | No saved postings yet. A posting you save appears here. |
| Başvurulan boş | Başvurdum diye işaretlediğin ilanlar burada görünür. | Postings you mark as applied appear here. |
| Analiz yok | Henüz analiz edilmedi | Not analysed yet |
| Bant | İyi eşleşme / Orta eşleşme / Zayıf eşleşme | Good match / Fair match / Weak match |
| CV üret | Bu ilana özel CV üret | Tailor my CV to this posting |
| CV üretiliyor | CV'n bu ilana göre hazırlanıyor… | Tailoring your CV to this posting… |
| Gereksinim yok | Önce ilanı aç, eklentide uyumuna bakıp kaydet. | Open the posting first, check the fit in the extension and save it. |
| Düşük skor notu | Eksik beceriler CV'ne eklenmez, yalnız CV'nde olanlar bu ilana göre öne çıkarılır. | Missing skills are not added to your CV; only what is already there is brought forward. |
| Sonuç saklanmaz | Bu CV hesabında saklanmaz. Sayfadan ayrılmadan indir. | This CV is not kept in your account. Download it before you leave. |
| Değişmedi | CV'nde yeniden yazılacak bir bölüm bulunmadı. | There was nothing in your CV to rewrite. |
| Güvenli sonuç yok | Güvenli bir düzenleme üretilemedi, CV'n olduğu gibi duruyor. | A safe edit could not be made, so your CV is unchanged. |
| Yapıştır başlık | İlan metni yapıştır | Paste a posting |
| Yapıştır kısa | İlan metni en az 300 karakter olmalı. | The posting text must be at least 300 characters. |
| Bağlantı yok | Kaydetmek için ilan bağlantısını ekle. | Add the posting link to save it. |
| Mülakat paneli | Mülakat çalış | Practise for interviews |
| Skill Set paneli | Skill Set'im · {n} beceri | My skill set · {n} skills |
| Beceri ekle | Beceri ekle | Add a skill |
| Beceri uyarısı | Yalnızca gerçekten kullanabildiğin becerileri ekle. | Add only the skills you can really use. |
| Beceri zaten var | Bu beceri listende var. | This skill is already in your list. |
| Kaydedilmedi | Kaydetmediğin değişiklikler var. | You have unsaved changes. |
| Kasa kapalı | Kaydetme bu sunucuda kurulu değil. | Saving is not set up on this server. |
| Kota bitti | Bu ayki analiz hakkın doldu. | You have used this month's analyses. |
| Hatırlatma | Uyum skoru için eklentiyi kur ya da ilan metnini yapıştır. | Install the extension or paste a posting to see your fit score. |

`web/js/api.js` içindeki hata eşlemesine eklenecek kodlar: `saved_cv_not_found`, `saved_job_not_found`, `posting_missing`.

---

# 9. Test ve kabul

## 9.1 Her PR'dan önce
```powershell
.venv\Scripts\python -m pytest -n auto
```
```powershell
.venv\Scripts\python -m ruff check .
```
```powershell
.venv\Scripts\python -m mypy
```
```powershell
npm --prefix extension run build
```
```powershell
npm --prefix extension test
```
```powershell
npm --prefix extension run lint
```
```powershell
npm --prefix extension run test:e2e
```
Web testlerini `pytest` de çalıştırır (`test_web_app.py`). Tek dosya: `node --test web/tests/saved.test.mjs`.
`pytest --live` ve `scripts/llm_smoke.py` **çalıştırılmaz**, gerçek modele ücretli istek gönderir.

## 9.2 Uçtan uca elle deneme (demo sunucusu, sahte model)
1. `/` → Giriş yap → `/panel/` → iki zorunlu onay.
2. Tutorial 1: örnek PDF'i yükle, bir alanı düzelt, kaydet.
3. Tutorial 2: "Sonra kurarım". Tutorial 3: "Panele geç". Yeniden gir: tutorial çıkmaz.
4. Ara → bir ilanı kaydet, birini gizle, geri al.
5. İlan yapıştır → skor → bağlantı ekle → kaydet.
6. Kayıtlı ilan → gereksinimler → CV üret → PDF indir. Aynısını düşük skorlu ilanla yap.
7. Başvurdum → alt liste → geri al → gereksinimler duruyor.
8. Skill Set'e beceri ekle → aynı ilanı yeniden analiz et → koşul karşılanıyor.
9. TR ↔ EN, açık ↔ koyu, 375 px, yalnız klavye.
10. G10.5'teki site ve CRM denemesi.
11. Profil → veri kopyası → kayıtlı CV'yi sil → rızayı geri al → hesabı sil.

## 9.3 Gerçek modelle deneme (yalnız Yusuf yapar)
Geliştirme sırasında gerçek modele istek gönderme. G1 ve G6 bitince haber ver; Yusuf şunları dener:
- Aynı CV ve aynı 5 gerçek ilan: panelde yapıştırarak ve eklentide. Hedef: en çok 2 puan fark. Metinler birebir aynı değilse ilan iki kez okunur, küçük fark olabilir.
- Zor ilan seti (`tests/fixtures/zor-ilanlar/`, beklenen sonuçlar `.json` dosyalarında), süzgeç açık ve kapalı.
- 65 altı bir ilanda CV üretimi: uydurma var mı?

---

# 10. Bilinen tuzaklar

1. **Eklenti şeması katıdır.** Motor yeni alan döndürür ama eklenti eski kalırsa bütün analizler "Sonuç okunamadı" der. G1 ve G6.1 birlikte birleşir; eklentinin yeniden derlenip yüklenmesi gerekir.
2. **Satır sonlarını koru.** İlan metnine `" ".join(text.split())` uygulayıp motora verme. Bugünkü hata buydu.
3. **`posting` normalize edilmemiş olmalı.** Üretim hattı kendisi normalize eder.
4. **`evidence/` klasörünü toptan silme** (G9.2).
5. **`user_attested` listesini kaldırma** (G4.4). Ekranda gizlidir, uydurmayı önler.
6. **`mark_job` eski alanları korumalı.** Durum değişikliği yalnız kart ve `status` gönderir.
7. **`KEY_SETTINGS`:** skoru etkileyen yeni ayar oraya girmezse eski analiz önbellekten döner.
8. **Yeni sütun adı** `audit.py` yasak kelimelerinden birini içerirse göç çalışmaz. Kuralı gevşetme, adı değiştir.
9. **Aynı ilan, farklı adres.** Kayıt anahtarı `canonical_url` üzerinden çıkar; `utm_*`, `gclid`, `fbclid` atılır. Site başka parametre eklerse çift kayıt olabilir. Kariyer.net, LinkedIn, Youthall ve Indeed ile dene, sorun çıkarsa bildir.
10. **012 göçü** PostgreSQL'de `hirelign_crm` şemasını açar, kullanıcının yetkisi olmalı. SQLite'ta bir şey yapmaz.
11. **Testlerdeki yasak ifade taramaları** (`extension/scripts/yasak-ifade.mjs`, `test_mine_contract.py`) yeni metinleri de kapsar. Tarama kırılırsa metni düzelt, taramayı değil.
12. **`VAULT_KEY` değişirse** eski kayıtlar açılmaz. Geliştirmede veri tabanını sıfırla; canlıda anahtarı yedekle.
13. **Kökteki `disk-out.txt` ve `test_frontend_handoff.py`** eski kalıntılardır, bu işin parçası değil.

---

# 11. Açık konular ve varsayımlar

Aşağıdakiler için karar gelmedi; belge bu varsayımlarla yazıldı. Değişirse Yusuf bildirir.

| # | Varsayım | Etkilediği yer |
|---|---|---|
| V1 | Üretilen CV hesapta saklanmaz, indirilir | G3, G5 |
| V2 | Paketler: Ücretsiz ve "Pro hazırlanıyor"; fiyat ve ödeme yok | G5 |
| V3 | CV saklamayan aday mülakat ve kayıtlı listesini kullanır; arama, skor ve CV üretimi kapalı | G4 |
| V4 | TR/EN yalnız panelde; sitenin dili site ekibinin kararı | G8 |
| V5 | İlan uyarısı ve iş arama durumu Profil sayfasında kalır | G5 |
| V6 | İlan tarihi süzgeci ekranda yok, 30 gün sabit | G5 |
| V7 | Sitedeki iletişim formu CRM'e motor üstünden gider; form ayrı kayıttır, hesapla birleşmez | G10 |
| V8 | Senin bilgisayarındaki CRM **v6** sürümüdür. Daha yeniyse önce uçlarını G10.3 tablosuyla karşılaştır, fark varsa bildir | G10 |

**Yayından önce Yusuf'ta kalanlar:** rıza ve KVKK metninin hukuki kontrolü · veri sorumlusunun adı ve iletişimi · site formunun bilgilendirme metni · CRM'e giden olayların aydınlatma metninde anlatılması · gerçek modelle deneme · eklenti paketinin yayın adresiyle derlenmesi · `main` için grup onayı.

**Yusuf'a sor:** 2. bölümdeki kuralları etkileyen her şey, yeni bağımlılık, veri modeli değişikliği, kapsam dışı istek, silinmesi gereken test. Küçük kararlarda makul olanı seç ve PR'a yaz.