# Hirelign CRM v6

CV ve ilan eşleştirme platformunun başvuru, aday iletişimi ve kullanım analizleri için ayrı çalışan yerel CRM. Projenin tamamını (web sitesi, Chrome eklentisi ve CRM) birlikte çalıştırmak için ana klasördeki README.md dosyasını izleyin. Aşağıdaki adımlar CRM’i tek başına açar.

## Windows’ta açma

1. Python 3.11 veya 3.12 ve ilk kurulumda internet gerekir. Önceki sürümün 8020 sunucusu açıksa kapatın.
2. BASLAT.bat dosyasına çift tıklayın. İlk kurulumda bağımlılıklar yüklenir ve SQLite veritabanı oluşturulur.
3. Açılan tarayıcıda CRM’e giriş yapın. Ekip e-postaları ve rastgele parolalar konsolda ve local_data/demo.txt içinde görünür. Bu dosyayı paylaşmayın. Sunucu penceresi açık kalsın.
4. Üç kullanıcı oluşturulur. yonetici@hirelign.test tüm modüllere erişir. destek@hirelign.test aday geçmişi, destek, not ve CV talepleriyle çalışır. pazarlama@hirelign.test takma kimlikli davranış analizi, beceriler ve kampanya taslaklarını görür.
5. Tarayıcı açılmazsa http://127.0.0.1:8020/crm/ adresini kullanın. İsteğe bağlı Three.js süslemesi için /crm/?art=1 çevrimiçi CDN’den kod yükler. Normal görünüm haricî betik gerektirmez. Sunucuyu Ctrl+C ile durdurun.

Diğer platformlarda Python sanal ortamında python -m pip install -r requirements.txt ve python start.py komutlarını kullanın. HTML’ye çift tıklamak sunucuyu başlatmaz.

## Üç dakikalık bağlantı testi

1. İlk kurulumda 800 sentetik aday görünür. Formları aç bağlantısını kullanın. Yalnızca kurgu veriler girin.
2. CV inceleme talebi gönderin. Onay numarasını alıp CRM’i yenileyin. Test filtresinde yeni adayı ve CV taleplerinde başvuruyu gösterin. Sorumlu atayıp İnceleniyor, sonra sonuç yazarak Tamamlandı seçin.
3. Bize ulaşın formundan ikinci kayıt gönderin. Gelen kutusu → İletişim formu ile kaydı açın. Her gönderim yeni test profili açar. Başlangıçta iki ayrı gönderimden sonra toplam 802 hesap bulunur. Analiz sayısı değişmez.
4. Aday profilinden not ekleyin. Yenileyin ve kayıtlı notu kontrol edin. Pazarlama hesabıyla giriş yaptığınızda başvuru ve destek metinleri görünmez.
5. Asistana “Kaç CV inceleme talebi var?” veya “Kaç kişi iş buldu?” yazın. Asistan kural tabanlıdır. Seçili dönemi ve veri türünü kullanır. Satış simülasyonu kaldırıldı.
6. Test verisiyle karşılaştırma için Tüm kayıtlar seçin. Yaşam döngüsünde R/F ve kohort, kariyer sonuçlarında beyanlar, beceri bulutunda 15 örnek meslek bulunur. Kampanyalar taslaktır. Alıcılar kaydetme anında saklanır. Hiçbir kampanya gönderilmez.

## Ayarlar ve sınırlar

- Sadece localhost ve kurgu bilgiler için hazırlanmıştır. İletişim adresleri ve mesajlar yerel test veritabanına yazılır. Gerçek CV, müşteri veya erişim anahtarı yüklemeyin. Sunucu doğrudan internete açılmamalıdır.
- İletişim e-postası varsayılan olarak kapalıdır. Gmail için ana klasördeki FORM-EPOSTA-AYARLA.cmd yeterlidir. Elle kurulumda: .env.example dosyasını .env olarak kopyalayın. SMTP_HOST, SMTP_PORT (587), SMTP_FROM, SMTP_TO, gerekiyorsa SMTP_USER ve SMTP_PASSWORD girin. Yeniden başlatın. STARTTLS kullanılır. Test posta kutusu kullanın. Başarıyla kaydedilen form, e-posta iletiminden bağımsızdır. Paneldeki SMTP kabulü alıcının gelen kutusuna teslim garantisi vermez. Otomatik tekrar gönderim yoktur.
- Yeni yerel veritabanı local_data/crm-v6.db içinde oluşturulur. v5 verilerini ve yerel parolaları taşımayın. Ayrı klasörde açın. Aynı port kullanılıyorsa önce v5 sunucusunu durdurun.
- PostgreSQL için yalnızca test kopyasında docs/Hirelign-API-v6.md belgesindeki 009_crm revizyonunu kullanın. Kendi başına açılan SQLite sürümü bir UUID’nin motor tarafında var olduğunu doğrulamaz.
- Yeni motor alanları Analizler sayfasında bulunur. Test etmek için API belgesindeki örneği çalıştırın. Sentetik analizlerin skoru, hedefi ve kaynağı da kurgudur. Otomatik taramaları manuel işlemlere katmayın.
- Uygulama ve veritabanı testleri için Node 20+ ve Python ortamında python -m tests.check çalıştırın. Otomatik testler SQLite ve ASGI kullanır. Tarayıcı görünümü, Windows başlatıcısı, gerçek SMTP ve ağ üzerinden PostgreSQL bağlantısı doğrulanmadı. PostgreSQL tek kullanıcı modunda Alembic SQL geçişi, yabancı anahtar ve geri alma kontrol edildi.

## Teslim belgeleri

- docs/Hirelign-API-v6.md ve docs/openapi.json • web ve motor bağlantısı
- docs/kpi-tanimlari.md ve docs/mimari.md • metrikler ve akış
- database/er-diagram.png ve database/schema.sql • şema
- backend/ornek.py • sentetik adayların beyan, skor, talep ve iletişim kayıtlarını gerçek kullanıma benzetir (ilk kurulumda kendiliğinden, sonra `python -m backend.ornek`; gerçek kayıtlara dokunmaz)
- database/seed.json ve database/generator.cjs • örnek veri, yeniden üretmek için node database/generator.cjs
- tests/ • bağlantı ve ekran hesaplama kontrolleri
