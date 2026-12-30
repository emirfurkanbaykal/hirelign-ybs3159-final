# Yerel entegrasyon ve kabul notları

## Tek giriş noktası

| İşlev | Adres |
|---|---|
| 3B tanıtım | http://localhost:8000/ |
| Aday uygulaması | http://localhost:8000/panel/ |
| Motor | http://localhost:8000/api/v1/ |
| CRM ekip ekranı | http://127.0.0.1:8020/crm/ |

Her iki süreç yalnız yerel makineyi dinlesin. Panel ve site aynı origin'de kalsın. CRM arayüzü kendi servisine bağlanır. Aday tarayıcısı yalnız motora istek gönderir. CRM'in site test sunucusu, 8032 ve eski Streamlit 8501 bu uygulamanın başlangıç adresleri değildir.

## Bilgisayardaki hazır araçlar

Hazırlık sırasında Python 3.12.10, Node 26.15.1, npm.cmd ve Git 2.56.1 bulundu. PATH güncellenmediyse yeni terminal aç veya PowerShell'de aşağıdaki kurulumları doğrula. Yönetici hakları istemeden mevcut araçları kullan. Bu makinede Windows uygulama takma adı python.exe yanlış çalışabilir.

~~~powershell
& "$HOME\AppData\Local\Python\pythoncore-3.12-64\python.exe" --version
& "C:\Program Files\nodejs\node.exe" --version
& "C:\Program Files\nodejs\npm.cmd" --version
& "C:\Program Files\Git\cmd\git.exe" --version
~~~

Motor ve CRM için her birinin kendi klasöründe Python 3.12 ile ayrı .venv aç. Motor için requirements-dev.txt, CRM için requirements.txt kullan. Motorun extension klasöründe npm.cmd ci ve gerektiğinde mevcut Playwright'ın Chromium kurulumunu kullan. Ayrı bir Chrome kurulumuyla yapılması gereken manuel denemeyi Chromium testinden ayır. PDF için motor klasöründe sanal ortam Python'uyla `-m scripts.render_pdf --check` ve gerçek PDF açılış testi yap. Windows'ta eksik Pango için README yönergesini ve kurulu DLL yollarını denetle. Sistem kurulumu gerekiyorsa açıkça bildir. Sessizce yönetici ayrıcalığı isteme veya PDF hatasını gizleme.

## Gerçek uygulama ve sınırlı canlı doğrulama

1. API-AYARLA.cmd kullanıcıya ait anahtar giriş ekranıdır. Claude bunu kullanıcı yerine doldurmaz. Anahtar yalnız cookiez-project/.env içinde, OPENAI_API_KEY adlı ayarda kalır. Sunucu ayarlarını veya süreç ortamını ekrana dökme. Bir komutun içine, terminal geçmişine, ön yüze, CRM'e, eklentiye, Git'e, test raporuna veya ekran görüntüsüne anahtarı koyma. .env.example yalnız şablondur. Git teslimine sırları ve local_data klasörlerini alma.
2. Motorun çalışma dizini cookiez-project olmalı. Sanal ortamındaki Python ile önce `python -m alembic upgrade head`, sonra `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` çalıştır. BASLAT.cmd de bu yolu kullanmalı. scripts.demo_server, build_demo_app, DemoLLM, DemoHttp, sahte embedding, test anahtarı ve geçici demo veritabanı final başlatıcısında yer alamaz. Yusuf'un test araçlarını kaynakta koru. /health ve /health/ready yanıtları sunucuyla veritabanını sınar, model erişimini kanıtlamaz.
3. ENVIRONMENT=development yerel HTTP için korunur. Bu değer demo modu anlamına gelmez. LLM_PROVIDER=openai, JOBS_SOURCE=web_search. Mevcut LLM_MODEL, EMBEDDING_MODEL ve JOBS_WEB_SEARCH_MODEL tanımlarını ve hesap erişimini kontrol et. Model değişikliği ile maliyeti sessizce artırma. Model bulunamazsa ilgili özelliği ve hata kodunu raporla. Puanlama formula.py içinde kalır. OpenAI ayrıştırma, uygun servislerde metin üretimi, embedding ve ilan arama için kullanılır.
4. Kullanıcıya ait anahtarı motorun yerel .env dosyasından uygulamanın kendi ayar yönetimiyle al. Üst süreçteki farklı OPENAI_API_KEY veya yönlendirilmiş OPENAI_BASE_URL değerlerinin sessizce devreye girmesini önle. Önceki anahtarları değiştirme. Otomatik testleri ayrı ortam ve boş test veritabanlarıyla yürüt. Gerçek API üzerinden tüm pytest paketini, --live toplu testlerini, yük testlerini veya sürekli tekrar döngülerini çalıştırma. Schedulers kapalı kalsın.
5. İlk kurulumda mevcut scripts.llm_smoke aracının iki kısa isteğiyle bir kez gerçek bağlantıyı denetle. Ardından uçtan uca tek bir küçük kabul akışı için maliyetli istekleri asgari tut. 401/403, bakiye veya kota, kalıcı 429, model erişimi veya ağ hatasında ücretli denemeleri sürdürme. Sorunu açıkça göster. 429 anlık hız sınırı ile yetersiz bakiyeyi hata koduna göre ayır. İşlem başarısızsa sahte başarı verme.
6. Kurgusal ve benzersiz bir CV ile tam ilan metni kullan. CV okuma, web üzerinden bir ilan araması, ilan analizi, kaydetme, düşük skorda ilana özel CV, PDF ve CRM'de ilgili kayıtları doğrula. Gerçek sağlayıcının girdideki özgün bilgiyi kullandığını göster. Önceden doldurulmuş sonuç veya önbellek isabetini canlı test sayma. Eklenti, mülakat, hata yolları ve diğer kapsamı önce ağsız testlerle sına. Geniş canlı testler ve ek maliyetler için kalan işleri ayır. Raporda özellik bazında “gerçek API ile doğrulandı”, “yalnız otomatik test” veya “engelli” ayrımını yap. Anahtarı veya model girdisini yazmadan çağrı, süre, hata ve varsa token bilgisini ver. Sırf bir anahtar bulundu diye çalışıyor deme.
7. ZDR onayı, yurt dışı aktarım onayı ve veri sorumlusu bilgilerini uydurma. LLM_ZDR_CONFIRMED değerini doğrulama olmadan true yapma. Mevcut proje uyarısı uyarınca canlı testte de yalnız sentetik CV ve kurgu kişi kullan. Kayıt, giriş, rıza ve veri silme gerçekte çalışmalı. E-posta doğrulama için yerel konsol yolunu koru. Doğrulama ve sıfırlama tokenlarını rapora aktarma.

## Kalıcı CRM

İki ayrı kalıcı SQLite veritabanı ve iki ayrı sunucu kullan. yerel_hazirlik.py, CRM_SEED=0, CRM_SEND_OCCURRED_AT=false, CRM_POLL_SECONDS=1 ve ortak ENGINE_KEY ile motor için kalıcı VAULT_KEY ve AUTH_SECRET_KEY hazırlar. Mevcut ayarları koru. Yeni kurulumda yedek veri ekleme. Eklenti kimliği ve CORS ayarları birbiriyle uyumlu olmalı. Eski CRM 009_crm.py göçünü ayrıca çalıştırma. CRM dizininde kendi sanal ortamıyla `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8020` çalıştır. Ekip hesaplarının yerel local_data/demo.txt dosyasını sır olarak koru. Bu dosya adı motorun demo modunda çalıştığı anlamına gelmez. Sunucuları kapatıp açınca adayın UUID'si, şifreli CV'si, ilanları ve CRM geçmişi korunmalı.

## v1.2'de bulunan bağlantı sorunları

1. tanitim-v1.2/site/interface.js içindeki authAPI değerleri null. loginURL köke dönüyor ve şifremi unuttum düğmesi bağlantısız. Motorun web/js/api.js ve app/api/routes/auth.py sözleşmelerini kullan. Tüm giriş noktaları aynı oturuma bağlansın. Gerekirse /panel/ altında doğrudan ilgili giriş, kayıt veya sıfırlama görünümünü aç. Tercihen v1.2 tasarımını koruyan tek bir kimlik akışı kullan.
2. /api/v1/auth/login form kodlu username ve password bekliyor. Web istemcisi aynı sekmede sessionStorage içindeki hirelign.token ile çalışıyor. Sadece JSON POST yapıp sayfa değiştirme. Mevcut istemci mantığını paylaş, tokenı URL'ye veya kalıcı depoya yazma. Yerel kullanıcı adı e-posta biçiminde olmayabilir. Girişten sonra ikinci kez parola istemeden panele ulaş, çıkış ve yeniden giriş dene.
3. /api/v1/auth/signup e-posta ve parola bekliyor. 202 e-posta doğrulama aşamasıdır. /forgot ve /reset akışlarını ve gerçek SMTP olmadan yerelde doğrulama bağlantısının kontrollü alınmasını dene. Gerçek hesap servisini ve yerel doğrulama bağlantısını kullan. Kayıt başarısını sahte oturuma dönüştürme. Site onayıyla zorunlu iki panel onayını otomatik işaretleme.
4. site/pages.js ve site/iletisim/index.html içinde eski /api/v1/contact adresi var. Tek sayfa geçişi ve doğrudan bağlantı aynı formu çalıştırsın. /api/v1/site/contact üzerinden ilet. data.allow=false sabitini isteğe bağlı, boş başlayan izinle bağla. Kullanılmayan ADRES gibi yer tutucuları gösterme ve gerçek adres uydurma. Bu sürümde bulunmayan bir CV inceleme formu icat etme.
5. Kök JS ve CSS yollarını, alt dizinlerin index.html dosyalarını, base adreslerini, ekip görsellerini ve Three.js erişimini G8'in izin listesiyle uyumlu yap. Ana sayfadan ve doğrudan alt sayfadan gir. Normal yenileme, geri, ileri ve kapılara dönüşü dene. /api ve /docs yollarını gölgeleme. Site özelliği olmayan sunucularda yanlış başarı mesajı gösterme.

## CRM'de otomatik güncelleme

Mevcut crm/app.js içinde reload() girişte ve bazı işlemlerde /api/v1/insights/snapshot çeker. Motorun kuyruğunu kısaltmak açık tarayıcı ekranını tek başına yenilemez. CRM kaynak kodunu da güncelle. Aşağıdaki süreler yerel uygulama için önerilen kabul hedefleridir.

- Ekip oturumu açıkken görünür sekmede, başka işlem yapmadan yeni bir site mesajı en geç 5 saniyede Gelen Kutusu'na, motor olayı en geç 5 saniyede ilgili aday ve sayaca yansısın. Gecikmeyi form yanıtı veya işlem tamamlanması ile görünür satır arasında ölç. Tam sayfa yenileme yok.
- Basit çözüm olarak 1–2 saniyelik, çakışmayan ve yalnız görünür oturumda çalışan sorgu veya mevcut araçlarla hafif sürüm kontrolü kullan. Her yanıtta clock değişiyor. Yalnız saate bakarak tüm ekranı sürekli yeniden çizme. Ağır veri varsa hafif değişiklik sinyali ve gerektiğinde yetkili snapshot al. Yeni bağımlılık gerekmiyor.
- Açık modalı, yazılan notu, odağı, kaydırmayı, filtreyi, seçimi ve sayfayı koru. Filtre sonucu gizliyorsa filtreyi zorla değiştirmeden yeni veri bildirimi göster. Arka planda beklet, geri dönünce hemen kontrol et. Oturum kapanınca dur, eski isteğin başka role veri göstermesini engelle. Kopma durumunda bekleme aralığını artır, bağlantı dönünce veriyi al. Bir kaydı iki kez sayma. Rol ve veri gizleme kurallarını koru.
- İki pencereyle dene. Birinde CRM admin veya destek hesabı, ilgili dönem ve Tüm kayıtlar filtresi açık olsun. Ötekinde siteden benzersiz başlıklı kurgusal mesaj gönder. HTTP 201 yanıtında yalnız receipt var mı, kayıt aynı numarayla ekranda mı, kaç saniye sürdü? Sonra adayda CV yükle, ilan analiz et ve CV üret. Yönetici ekranında cv, analysis, opt ve ilgili özetleri doğrula. Yetkisiz rolde aynı kayıt görünmemeli.
- CRM'i durdur. Adayın kariyer beyanını değiştir. Panel kullanılabilir kalmalı. İletişim formu 503 ile anlaşılır hata vermeli ve depolanmamalı. CRM'i aç. Beyanın bir kez ulaştığını, başarısız formun kendiliğinden gitmediğini ve yeni formun çalıştığını göster. Rıza değişimi, yetki, aday veri kontrolü ve ardından kurgusal hesabın silinmesini dene. Bağımsız form kalsın. Kişisel veri kontrolünü silmeden önce yap.

## Test kanıtları

İlk pakette Node ile web testleri 111/111, 3B gezinme testinde 320, 390, 768, 1024, 1440 ve 1920 genişlik kontrolleri geçti. Bunlar tarayıcı görsel kabulü değildir. CRM'in kendi tests/check.py ve ana klasördeki crm_dogrula.py önceki izole ASGI denemesinde geçti. Yeni kodla hepsini yeniden koştur. crm_dogrula.py için CRM'in sanal ortamını kullan. Bu iki betik alıcıyı sınar. Açık pencereli canlı yerel denemelerin yerine geçmez.

Son raporda ölçüm zamanı, girdi, beklenen, gerçek sonuç ve kanıt yeri bulunsun. Sırları ve kişisel verileri gizle. Normal Chrome'da kullanıcı tarafından yapılması gereken eklenti yüklemesi varsa kopyalanabilir tam klasör yolunu yaz. Gece sonunda kullanıcıya çalıştırılabilir klasörü ve nelerin doğrulanamadığını göster.