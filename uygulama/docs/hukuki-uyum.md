# Hukuki uyum: yapılanlar ve yayın öncesi kalan adımlar

> Bu belge hukuki danışmanlık değildir. Kodun neyi garanti ettiğini ve gerçek kullanıcıya
> açılmadan önce bir hukukçunun neye bakması gerektiğini listeler. Ders sunumunda "Hukuki uyum
> ve sınırlar" bölümü olarak kullanılabilir.

**Şu anki durum:** Uygulama bir MVP'dir ve yalnızca **örnek (sentetik) veriyle** çalıştırılmalıdır.
`ENVIRONMENT=production` ayarı, aşağıdaki B bölümündeki teknik bayraklar
(`LLM_ZDR_CONFIRMED`, `DATA_CONTROLLER_NAME`, `DATA_CONTROLLER_CONTACT`) olmadan açılmaz.

## A. Kodda yapılmış olanlar

| Konu | Ne yapıldı | Nerede |
|------|-----------|--------|
| Açık rıza (KVKK md. 5, 9) | CV işlenmeden önce iki ayrı kutu: işleme rızası ve yurt dışına (OpenAI) aktarım rızası. Kutular boş başlar. Rıza sürümlüdür; politika değişince yeniden istenir. Sunucu rıza olmadan CV'ye dokunmaz (`403 consent_required`). | `app/api/routes/consent.py`, `tests/test_consent_architecture.py` |
| Aydınlatma (KVKK md. 10) | Aydınlatma metni girişten önce okunabilir. Veri sorumlusu ve başvuru adresi sunucu ayarından gelir (`GET /api/v1/legal`). Üretim ortamı bu bilgiler olmadan açılmaz. | `app/api/routes/legal.py`, `app/core/config.py` |
| Veri minimizasyonu | CV ve ilan metni diske, veritabanına veya loglara yazılmaz; istek bitince bellekten düşer. Sunucu yalnızca kullanım kaydı tutar (süre, token sayısı, başarı). İş aramasına ad ve iletişim bilgisi gitmez. | `app/db/audit.py` (yasak sütun denetimi), `tests/test_db_privacy_audit.py` |
| Saklama süresi | Kullanım kayıtları 90 gün sonra silinir (`MAX_RETENTION_DAYS`, `scripts/purge_retention.py`). | `app/services/retention` |
| İsteğe bağlı saklama | CV, kullanıcı "CV'mi kaydet" dediğinde ad ve iletişim bilgileri dahil tam olarak saklanır; "iş uyarısı" yalnızca kullanıcı isterse açılır. Veriler Fernet ile şifrelenir (`VAULT_KEY`), kullanıcı istediği an kalıcı olarak siler. | `app/services/vault` |
| Silme hakkı (KVKK md. 7, 11; GDPR md. 17) | `DELETE /api/v1/users/me`: hesap, kayıtlı CV, uyarı ve kullanım kayıtları fiziksel olarak silinir; işlem geri alınamaz. Rıza kapısının arkasında değildir. | `app/services/accounts/service.py` |
| Roller | Hesapta bir rol alanı (`user` / `admin`) bulunur ve her istekte veritabanından okunur. Bu sürümde yönetim ekranı ve yönetim uçları **yoktur**; CRM ve yönetim işi ayrı bir iştir. Bu yüzden hiçbir kişi, bu uygulamadan başka bir hesabın bilgisini göremez. | `app/db/models.py` (`users.role`) |
| Beğenilen ve başvurulan ilanlar (**yeni**) | İşler sayfasında beğenilen, başvurulan ve gizlenen ilanlar yalnızca kullanıcı düğmeye basınca, kayıtlı CV gibi şifreli saklanır. Kart (unvan, şirket, şehir, bağlantı), skor özeti ve ilandan okunan gereksinimler tutulur; ilan metni ve CV'den alıntı tutulmaz. En fazla 300 kayıt. Tek düğmeyle silinir (`DELETE /api/v1/users/me/saved-jobs`), hesap silinince gider, veri kopyasına dahildir. | `app/services/vault`, `tests/test_jobs_page.py` |
| Mülakat çalışma sayfası (**yeni**) | Soru havuzu elle yazılmış, özgündür ve herkes için aynıdır; hakkında kişisel veri yoktur. Sorular gerçek mülakat soruları değildir ve hiçbir şirketin sorduğu iddia edilmez; her kategori dayandığı kamuya açık kaynağı gösterir (örn. resmi belgeler). Yapay zekâ yalnızca kullanıcı isterse ek soru yazar (istekte CV yoktur; yalnızca kategori ve seviye) ve bu sorular "insan kontrol etmedi" diye işaretlenir. Yazılan cevaplar ve soru metinleri hiçbir yerde saklanmaz ve loglanmaz; yalnızca çağrının maliyeti kaydedilir. Yalnızca yazılı cevap alınır, ses ve görüntü alınmaz. Ayrımcılık yasağı gereği (İş Kanunu md. 5, 6701 sayılı Kanun) yaş, medeni durum, çocuk, hamilelik, din, etnik köken, sağlık, engellilik ve askerlik konularında soru yazılmaz; model yine de yazarsa sunucu o soruyu eler. Geri bildirim yalnızca cevaba yöneliktir, kişiyi değerlendirmez; önerilen sıralamada kişinin yazmadığı bir bilgi veya sayı yer almaz. | `app/services/interview`, `tests/test_interview.py` |
| Reklam alanı: "Sponsorlu" kart (**yeni**) | Mülakat kategorisinde, kategoriye bağlı tek bir kart gösterilebilir; **kişiye bağlı değildir**: CV, analiz veya hesap bilgisi sponsora gönderilmez ve bağlantıya eklenmez. Kart her zaman "Sponsorlu" etiketiyle çıkar (reklamın açıkça belli olması), yalnızca https bağlantı kabul edilir ve soruların sırasını veya içeriğini değiştirmez. Varsayılan olarak boştur (`SPONSORS_FILE`). Tıklama sayısı tutulmaz (kullanıcı bilgisi tutmayan bir sayaç ileride eklenebilir). Sponsorla yapılacak sözleşme ve ortaklık (affiliate) şartları işletmecinin işidir; sponsor sitesinin kendi gizlilik politikası geçerlidir. Gerçek kullanıma geçmeden önce hukuki inceleme gerekir. | `app/services/interview/sponsors.py`, `tests/test_interview.py` |
| Profil (**yeni**) | "Profilim" sayfası hesabın hangi bilgilerle tutulduğunu, rıza tarihini, saklananları gösterir; kopya ve silme oradan da erişilir. | `GET /api/v1/users/me` |
| Bilgi edinme ve taşınabilirlik (KVKK md. 11; GDPR md. 15, 20) | **Yeni:** `GET /api/v1/users/me/export` hesap hakkında tutulan her şeyi JSON olarak verir. Şifre ve anahtar özetleri (hash) dahil edilmez. Arayüzde "Verilerimin bir kopyasını indir" butonuyla kullanılır. | `app/services/accounts/export.py` |
| Otomatik karar (KVKK md. 11/g) | Skor yalnızca kullanıcının kendisine tavsiye olarak gösterilir; işverene gönderilmez ve kimse adına karar vermez. Kullanıcı kırmızı sonuçta da başvurabilir. Mesaj skorun nedenini söyler. Sınıra yakın skorlar "kesin değil" diye işaretlenir (**yeni:** `borderline`). | `app/services/decision` |
| Uydurma yok | Optimizasyon CV'ye bulunmayan bir olgu ekleyemez (halüsinasyon denetimi). Eksik bir beceri yalnızca kullanıcı kutuyu kendisi işaretlerse eklenir ve "kullanıcı beyanı" olarak etiketlenir. | `app/services/hallucination`, `skills.user_attested` |
| E-posta (6563 / İYS) | Yalnızca hizmet bildirimi gönderilir: hesap doğrulama, şifre sıfırlama ve kullanıcının açtığı iş uyarısı. Uyarı için ayrı bir onay kutusu vardır. Her e-postada tek tıkla abonelikten çıkma bağlantısı bulunur. Reklam veya tanıtım içerikli e-posta gönderilmez. | `app/services/mail`, `app/api/routes/unsubscribe.py` |
| Hesap güvenliği | bcrypt (üretimde en az 12 tur), oturum kullanıcı çalışırken yenilenir ama girişten en fazla 12 saat sonra biter (**yeni**), şifre değişince tüm oturumlar düşer, e-posta doğrulama, tek kullanımlık ve 1 saat geçerli sıfırlama bağlantısı, deneme sınırı, hesap avcılığına karşı aynı cevap, Google kimliği imza doğrulaması. | `app/services/identity`, `app/core/security.py` |
| Üçüncü taraf yok | Arayüz analitik, reklam, CDN veya dış font yüklemez. Content-Security-Policy yalnızca Google ile giriş betiğine izin verir (**yeni:** önceki kural bu betiği de engelliyordu, düzeltildi). Tarayıcıda CV saklanmaz; tema ve dil tercihi yalnızca kullanıcı izin verirse saklanır. | `web/index.html`, `tests/test_web_app.py` |
| Sağlayıcı beyanı | Üretim ortamı `LLM_ZDR_CONFIRMED=true` olmadan açılmaz (OpenAI sıfır veri saklama). | `docs/zdr-onay-listesi.md` |

## B. Yayın öncesi yapılması gerekenler (kod dışı)

Her madde gerçek kullanıcıya açılmadan önce tamamlanmalıdır. Sorumlu ve tarih sütununu ekip
doldurur.

| # | Adım | Neden | Sorumlu / tarih |
|---|------|-------|-----------------|
| 1 | **Veri sorumlusunu belirleyin** (şirket veya kişi), `.env` dosyasına `DATA_CONTROLLER_NAME` ve `DATA_CONTROLLER_CONTACT` değerlerini yazın. | Aydınlatma metni veri sorumlusunu adıyla belirtmek zorundadır (KVKK md. 10). | |
| 2 | **Yurt dışına aktarım dayanağını hukukçuyla netleştirin.** 7499 sayılı Kanun'la değişen KVKK md. 9'a göre düzenli aktarımda (her CV'nin OpenAI'ye gitmesi gibi) yeterlilik kararı yoksa **uygun güvence** gerekir. Bunun yolu tipik olarak Kurul'un **standart sözleşmesidir** (veri sorumlusundan veri işleyene). Sözleşme imzalandıktan sonra **5 iş günü içinde** Kurum'a bildirilir. Açık rıza artık yalnızca **arızi** (ara sıra yapılan) aktarımlar için dayanak olabilir. Uygulamadaki "yurt dışı" onay kutusu şeffaflık açısından kalabilir, ama tek başına yeterli olmayabilir. | Uygulamanın en önemli hukuki riski budur. | |
| 3 | OpenAI ile veri işleme sözleşmesi (DPA) ve sıfır veri saklama (ZDR) onayı; `docs/zdr-onay-listesi.md` dosyasındaki 10 madde. | Sağlayıcının veriyi saklamadığı yazılı olarak teyit edilmeli. | |
| 4 | **Aydınlatma metni ve açık rıza metni** hukukçu tarafından gözden geçirilsin (metinler: `web/js/i18n.js`, `kvkk1`-`kvkk7`, `consentX1`-`consentX4`). | Aydınlatma metninin içermesi gereken unsurlar mevzuatla belirlenmiştir. | |
| 5 | **Kullanım Koşulları** metni yazılsın. Uygulama "Gizlilik Politikası ve Koşullar" sürümünü kabul ettiriyor, ama ayrı bir koşullar metni henüz yok. Asgari içerik: hizmetin tanımı, yapay zekânın hata yapabileceği ve skorun tavsiye niteliğinde olduğu, kullanıcının yüklediği içerikten kendisinin sorumlu olduğu, sorumluluk sınırı, hesap kapatma, uygulanacak hukuk. | Kabul edilen metnin gerçekten var olması gerekir. | |
| 6 | **VERBİS** kayıt yükümlülüğü değerlendirilsin; yükümlüyse **kişisel veri saklama ve imha politikası** hazırlansın. | Kayıt muafiyeti Kurul kararlarındaki eşiklere bağlıdır. | |
| 7 | **Veri ihlali prosedürü:** kim fark eder, kim karar verir, Kurul'a ve ilgili kişilere nasıl bildirilir. Kurul'a bildirim için uygulamada beklenen süre en geç 72 saattir. | Bir ihlal anında hazırlıksız kalmamak için. | |
| 8 | **Yaş sınırı** kararı (ör. 18 yaş ve üstü) ve koşullarda belirtilmesi. | Reşit olmayanların verisi ayrıca hassastır. | |
| 9 | E-posta türünün (hizmet bildirimi, ticari ileti değil) hukukçu tarafından teyidi; İYS kaydı gerekip gerekmediği. | 6563 sayılı Kanun ve İYS kapsamı gri alandır. | |
| 10 | Ücretli plan açılırsa: mesafeli satış sözleşmesi, ön bilgilendirme formu, cayma hakkı (6502 sayılı Kanun), fatura, ödeme kuruluşu (kart verisi asla bizde tutulmaz). | Şu an ödeme yok; plan alanını yönetici elle ayarlıyor. | |
| 11 | "Hirelign" adı için TÜRKPATENT marka araştırması; "Biz kimiz" sayfasına gerçek ekip bilgisi. | Ad çakışması ve şeffaflık. | |
| 12 | Sunucu: HTTPS zorunlu, `AUTH_SECRET_KEY` ve `VAULT_KEY` güvenli bir kasada ve yedekli, veritabanı yedekleri şifreli, loglar CV içermiyor (kontrol edildi). | Teknik ve idari tedbirler (KVKK md. 12). | |

## C. Sunumda söylenebilecek kısa özet

- Rıza alınmadan hiçbir CV işlenmez. CV yalnızca kullanıcı kaydettiğinde, tam ve şifreli saklanır; yüklenen PDF ve ilana özel üretilen CV saklanmaz. Bu metinler hukuki incelemeden geçmemiştir.
- Kullanıcı verisini istediği an indirebilir ve tek seferde kalıcı olarak silebilir.
- Skor bir tavsiyedir; kimse adına karar vermez, nedenini açıklar, sınıra yakınsa bunu söyler.
- Yapay zekâ CV'ye olmayan bir şey ekleyemez; bunu kod düzeyinde denetleyen bir mekanizma var.
- Yayına çıkmanın önündeki iş kod değil, sözleşmedir: OpenAI ile standart sözleşme ve DPA,
  veri sorumlusunun belirlenmesi, metinlerin hukukçu onayı.

## Kaynaklar

- KVKK, Standart Sözleşmeler ve Bağlayıcı Şirket Kurallarına İlişkin Dokümanlar:
  https://www.kvkk.gov.tr/Icerik/7938/Standart-Sozlesmeler-ve-Baglayici-Sirket-Kurallarina-Iliskin-Dokumanlar-Hakkinda-Kamuoyu-Duyurusu
- KVKK, Standart Sözleşme Bildirim Modülü duyurusu:
  https://www.kvkk.gov.tr/Icerik/8043/Standart-Sozlesme-Bildirim-Modulu-Hakkinda-Kamuoyu-Duyurusu
- KVKK, Standart sözleşmelerde dikkat edilecek hususlar (5 Şubat 2025):
  https://www.kvkk.gov.tr/Icerik/8170/Yurt-Disina-Kisisel-Veri-Aktariminda-Kullanilacak-Standart-Sozlesmelerde-Dikkat-Edilmesi-Gereken-Hususlara-Iliskin-Kamuoyu-Duyurusu
