# LLM_ZDR_CONFIRMED onay listesi (Zero Data Retention)

`LLM_ZDR_CONFIRMED=true` bir **beyandır**: kod, OpenAI hesabında sıfır veri saklama
(ZDR) olduğunu kendisi doğrulayamaz. Bayrağı yalnızca aşağıdaki tüm maddeler gerçekten
doğruysa `true` yap. Bayrak `ENVIRONMENT=production` iken zorunludur; geliştirmede
`false` kalabilir ve **gerçek kullanıcı CV'si yerine yalnızca örnek (sentetik) veri**
kullanılır.

| # | Madde | Kanıt / nereden bakılır | Onay (tarih, ad) |
|---|-------|--------------------------|------------------|
| 1 | OpenAI ile ZDR (sıfır veri saklama) anlaşması veya hesap ayarı **yazılı olarak** etkin | OpenAI hesabı / satış yazışması | |
| 2 | ZDR, kullandığımız **organizasyon ve proje** için geçerli (başka bir hesap değil) | platform.openai.com → Settings → Data controls | |
| 3 | Kullandığımız modeller (`LLM_MODEL`, embedding modeli) ve uç noktalar ZDR kapsamında | OpenAI veri kontrolleri belgesi | |
| 4 | İlan aramasındaki `web_search` aracı için kapsam ayrıca kontrol edildi (araç ZDR dışında olabilir; bu aramaya yalnızca iş unvanı, beceri ve şehir gider, CV gitmez) | OpenAI belgesi | |
| 5 | Uygulama istekleri `store: false` ile gönderiyor (web araması çağrısında doğrulandı) | `app/services/jobs/web_search.py` | |
| 6 | API anahtarı yalnızca sunucu `.env` dosyasında; depoda ve sohbette yok | `git log --all -- .env` boş | |
| 7 | Sunucu kayıtları (log) CV metni veya ilan metni içermiyor | `uvicorn` çıktısı örnek bir istekten sonra kontrol edildi | |
| 8 | **Veri sorumlusu** ve başvuru adresi `.env` dosyasına yazıldı (`DATA_CONTROLLER_NAME`, `DATA_CONTROLLER_CONTACT`; üretim bunlar olmadan açılmaz) | `GET /api/v1/legal` cevabında `configured: true` | |
| 9 | Aydınlatma metni ve açık rıza beyanı bir hukukçu tarafından gözden geçirildi | Hukukçu notu | |
| 10 | Yurt dışına aktarımın dayanağı netleşti: OpenAI ile KVKK standart sözleşmesi imzalandı ve 5 iş günü içinde Kurum'a bildirildi (ya da hukukçunun belirlediği başka bir uygun güvence). Uygulamadaki açık rıza kutusu tek başına yeterli sayılmaz. | Hukukçu notu, bildirim kaydı; `docs/hukuki-uyum.md` B-2 | |

## Sonuç

- 1–10 maddenin hepsi onaylandıysa `.env` içine `LLM_ZDR_CONFIRMED=true` yaz.
- Herhangi biri boş veya belirsizse bayrağı **ekleme**. Sunucu `production` modunda
  açılmaz, geliştirmede ise yalnızca örnek veriyle çalış.
