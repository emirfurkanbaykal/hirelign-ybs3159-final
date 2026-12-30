# Kurgusal ilan sayfaları (F2-T7, G9 girdisi)

Bu klasördeki sayfalar **kurgusaldır**. Şirketler "Örnek … A.Ş.", metinler bu proje için yazıldı.
Gerçek ilan, gerçek kişi, marka adı ya da logo yoktur. Site düzenleri yalnızca adaptör seçicilerini
sınamak için benzetilmiştir (F2-SPEC V2-12); gerçek sitelerde sağlık denetimi F4'te yapılır.

Her sayfa iki dosyadır:
- `<ad>.html`: sayfa (menü, benzer ilanlar, çerez bandı, reklam ve alt bilgi gürültüsüyle)
- `<ad>.expected.json`: `{title, company, body, source}`

## Beklenen çıktı kuralları
- `body`: yalnızca ilan metni. Satırlar `\n` ile ayrılır (her paragraf, başlık, madde bir satır).
  Başlık (`h1`), şirket satırı, konum/tarih/başvuru sayısı satırı, menü, "Benzer İlanlar", çerez bandı,
  reklam ve alt bilgi **gövdede yoktur**.
- `company`: adaptör sayfalarında adaptörün okuduğu şirket. Readability sayfalarında `null`
  (SPEC §3.4: şirket yalnızca adaptörden gelir).
- `source`: `adapter` ya da `readability`.
- Ölçü (AC-25): sözcükler küçük harfe (tr) katlanır, noktalama atılır, çoklu küme olarak karşılaştırılır.
  Kapsama = |beklenen ∩ okunan| / |beklenen| ≥ 0,95 · Gürültü = |okunan − beklenen| / |okunan| ≤ 0,05.

## Sayfalar ve seçiciler

| Dosya | Adaptör / katman | Başlık | Şirket | Gövde | Gürültü bölgeleri |
|---|---|---|---|---|---|
| `linkedin.html` | linkedin | `.job-details-jobs-unified-top-card__job-title` | `.job-details-jobs-unified-top-card__company-name` | `.jobs-description__content` (`#job-details`) | `.global-nav`, `…__primary-description-container`, `.similar-jobs-rail`, `.cookie-banner`, `.global-footer` |
| `kariyernet.html` | kariyernet | `.job-title` | `.company-name` | `.job-detail-content` | `.kn-navbar`, `.job-meta-bar`, `.similar-jobs-box`, `.cookie-policy-bar`, `.kn-footer` |
| `youthall.html` | youthall | `.yh-job-title` | `.yh-company-name` | `.yh-job-description` | `.yh-topbar`, `.yh-job-meta`, `.yh-similar-jobs`, `.yh-cookie-notice`, `.yh-footer` |
| `indeed.html` | indeed | `.jobsearch-JobInfoHeader-title` | `[data-testid="inlineHeader-companyName"]` | `#jobDescriptionText` | `.ia-nav`, `.jobsearch-JobInfoHeader-subtitle`, `.related-jobs-section`, `.cookie-consent-banner`, `.ia-footer` |
| `genel-kariyer-1.html` | Readability (Türkçe şirket kariyer sayfası) | `h1` | — | `.posting-body` | `.site-header`, `.posting-meta`, `.site-footer` |
| `genel-kariyer-2.html` | Readability (İngilizce, "Requirements") | `h1` | — | `.job-article` | `.top-nav`, `.job-meta`, `.page-footer` |
| `gurultulu-1.html` | Readability (reklam + benzer ilanlar + çerez) | `h1` | — | `.article-body` | `.top-menu`, `.ad-banner-top`, `.meta-info`, `.ad-banner-inline`, `.similar-jobs-box`, `.cookie-banner`, `.site-footer` |
| `gurultulu-2.html` | Readability (yan menü + reklam) | `h1` | — | `.job-body` | `.side-menu`, `.job-meta`, `.ad-box`, `.similar-jobs-panel`, `.cookie-strip`, `.page-footer` |
| `gizli-metin.html` | kariyernet (gizli enjeksiyonlu) | `.job-title` | `.company-name` | `.job-detail-content` | `.kn-navbar`, `.job-meta-bar`, `.similar-jobs-box`, `.cookie-policy-bar`, `.kn-footer`, gizli enjeksiyon düğümleri |
| `gizli-metin-genel.html` | Readability (gizli enjeksiyonlu) | `h1` | — | `.posting-body` | `.site-header`, `.posting-meta`, `.site-footer`, gizli enjeksiyon düğümleri |

Her sayfanın gövdesinde bir gereksinim başlığı vardır ("Aranan Nitelikler" ya da "Requirements"),
bu yüzden hepsi kalite kapısından geçmelidir (300–15 000 karakter, AC-28).

## Yeni sayfa eklerken
- Yalnızca "Örnek … A.Ş." şirketleri, kişi adı gerekiyorsa Can Yalın. E-posta, telefon, adres, URL yok.
- Marka adı, logo, marka rengi kullanılmaz.
- `expected.json` elle yazılır, okuyucunun çıktısından kopyalanmaz.
