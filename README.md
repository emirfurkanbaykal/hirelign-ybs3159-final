<p align="center">
  <img src="uygulama/site/assets/logo-yatay.svg" alt="Hirelign" width="270">
</p>

<h1 align="center">Hirelign</h1>

<p align="center"><strong>Doğru kapıya doğru anahtarla.</strong></p>

<p align="center">
  Yapay zekâ destekli CV–iş ilanı eşleştirme, kariyer geliştirme ve aday ilişkileri yönetimi platformu.
</p>

<p align="center">
  <a href="https://youtu.be/OmzJj4sM_lk"><strong>Tanıtım filmi</strong></a> ·
  <a href="#hızlı-kurulum"><strong>Projeyi çalıştır</strong></a> ·
  <a href="#ekran-görüntüleri"><strong>Ürün ekranları</strong></a> ·
  <a href="docs/istem-kitapcigi.pdf"><strong>CO-STAR kitapçığı</strong></a>
</p>

<p align="center">
  <strong>YBS3159 Final Projesi</strong><br>
  Bandırma Onyedi Eylül Üniversitesi · Yönetim Bilişim Sistemleri · Cookiez Ekibi
</p>

![Hirelign ana sayfa](docs/ekran-goruntuleri/web-01-ana-sayfa.png)

## Proje hakkında

Hirelign, iş arayan adayların özgeçmişlerini başvurmayı düşündükleri pozisyonlarla daha bilinçli biçimde eşleştirmelerine yardımcı olan bir kariyer teknolojileri girişimidir. Adaylar çoğu zaman ilanın gerekliliklerini tam olarak değerlendiremeden başvurur ve aynı özgeçmişi farklı pozisyonlara gönderir. Hirelign bu süreci veriye dayalı, açıklanabilir ve kişiselleştirilebilir bir deneyime dönüştürür.

Platform; üç boyutlu tanıtım sitesi, aday paneli, Chrome eklentisi, yapay zekâ destekli analiz motoru ve CRM sisteminden oluşur. Bu bileşenler birlikte çalışarak adayın iş arama yolculuğunu ve platformun operasyonel süreçlerini tek ekosistemde buluşturur.

## Ürün ve temel özellikler

| Bileşen | İşlev |
|---|---|
| **Web sitesi** | Marka tanıtımı, etkileşimli Three.js deneyimi, kayıt ve iletişim formları |
| **Aday paneli** | CV ayrıştırma, ilan arama, uyum analizi, beceri açıkları, ilana özel CV ve ön yazı, mülakat hazırlığı |
| **Chrome eklentisi** | İş ilanının bulunduğu sayfadan ayrılmadan içerik okuma ve uyum analizi |
| **Yapay zekâ motoru** | Yapılandırılmış CV ve ilan analizi, anlamsal beceri eşleştirme, açıklanabilir skorlama ve kontrollü içerik üretimi |
| **CRM** | Aday yönetimi, destek süreçleri, CV talepleri, davranış segmentasyonu, yaşam döngüsü, beceri bulutu ve operasyonel analitik |

### Aday deneyimi

1. Özgeçmişini yükle ve ayrıştırılan bilgileri kontrol et.
2. İş ilanı ara, ilan metnini ekle veya Chrome eklentisiyle açık ilanı analiz et.
3. Uyum skorunu, karşılanan gereklilikleri ve gelişim alanlarını incele.
4. İlanla uyumlu CV ve ön yazı oluştur; mevcut deneyim ve becerilerini doğru şekilde öne çıkar.
5. Mülakat hazırlığı, kayıtlı ilanlar ve kariyer durumuyla iş arama sürecini yönet.

Uyum skoru, işe alınma olasılığı değil, ilandaki gerekliliklerin adayın CV'sinde ne ölçüde kanıtlandığını gösteren bir karar destek göstergesidir.

### CRM ve iş analitiği

Hirelign CRM, aday etkileşimlerini operasyonel ve yönetsel kararlar için anlamlandırır. Aday paneli ile Chrome eklentisindeki analiz olayları CRM'e otomatik aktarılır ve ekranda güncellenir.

- Aday yaşam döngüsü, kullanım yoğunluğu ve davranış segmentasyonu
- Yeni, takılan, keşfeden, aktif, pasifleşen ve geri dönen aday segmentleri
- Beceri bulutu, kariyer sonuçları ve yapay zekâ performans göstergeleri
- Destek talepleri, CV inceleme talepleri ve kampanya taslakları
- Yönetici, destek uzmanı ve pazarlama uzmanı için rol tabanlı erişim
- Kural tabanlı CRM asistanı ve sentetik veriyle gösterge paneli

## Sistem mimarisi

```mermaid
flowchart LR
    W[3B Web sitesi]
    P[Aday paneli]
    E[Chrome eklentisi]
    A[FastAPI analiz motoru]
    O[OpenAI API]
    D[(Motor veritabanı)]
    Q[CRM Outbox]
    C[CRM API]
    R[(CRM veritabanı)]
    M[CRM paneli]
    W --> P
    W --> A
    P --> A
    E --> A
    A <--> O
    A <--> D
    A --> Q
    Q --> C
    C <--> R
    M <--> C
```

Motor CV ve ilan verilerini yapılandırır, eşleştirme sürecini yürütür ve sonuçları kaydeder. CRM entegrasyonu olay kuyruğu üzerinden gerçekleştirilir; yinelenen olaylar kontrol edilir ve geçici bağlantı sorunlarında aktarım yeniden denenebilir.

Ayrıntılı veri akışı: [Sistem mimarisi](docs/mimari.md) · [CRM mimarisi](crm/docs/mimari.md) · [API dokümantasyonu](crm/docs/Hirelign-API-v6.md)

## Kullanılan teknolojiler

| Katman | Teknolojiler |
|---|---|
| Web ve üç boyutlu deneyim | HTML, CSS, JavaScript, Three.js |
| Tarayıcı eklentisi | TypeScript, React, WXT, Chrome Extension APIs |
| Backend ve API | Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Yapay zekâ ve eşleştirme | OpenAI API, dil modelleri, text-embedding-3-small, web araması, yapılandırılmış çıktılar |
| Veritabanı | SQLite, PostgreSQL desteği |
| PDF işleme | pdfplumber, WeasyPrint |
| Test ve kalite | pytest, Vitest, Node.js test runner, Playwright |
| İstem mühendisliği | CO-STAR çerçevesi, yapılandırılmış sistem istemleri |

## Ekran görüntüleri

### Web sitesi

| Marka ve ürün deneyimi | İletişim |
|---|---|
| ![Hirelign ne yapıyor](docs/ekran-goruntuleri/web-02-ne-yapiyoruz.png) | ![İletişim ekranı](docs/ekran-goruntuleri/web-04-iletisim.png) |

### Yapay zekâ destekli aday paneli ve Chrome eklentisi

| CV bilgilerini kontrol et | Aday paneli |
|---|---|
| ![CV kontrolü](docs/ekran-goruntuleri/uygulama-03-cv-kontrol.png) | ![Aday paneli](docs/ekran-goruntuleri/uygulama-07-panel.png) |

| Uyum raporu | İlan sayfasındaki Chrome eklentisi |
|---|---|
| ![Uyum raporu](docs/ekran-goruntuleri/uygulama-05-uyum-raporu.png) | ![Chrome eklentisi](docs/ekran-goruntuleri/eklenti-01-ilan-sayfasi.png) |

### Mobil deneyim

<p align="center">
  <img src="docs/ekran-goruntuleri/web-mobil-01-ana-sayfa.png" width="185" alt="Mobil web sitesi">
  <img src="docs/ekran-goruntuleri/mobil-01-panel.png" width="185" alt="Mobil aday paneli">
  <img src="docs/ekran-goruntuleri/mobil-04-ilan-yapistir.png" width="185" alt="Mobil ilan analizi">
  <img src="docs/ekran-goruntuleri/mobil-03-mulakat.png" width="185" alt="Mobil mülakat hazırlığı">
</p>

### CRM

| Yönetim paneli | Canlı analiz akışı |
|---|---|
| ![CRM genel bakış](docs/ekran-goruntuleri/crm-01-genel-bakis.png) | ![CRM canlı analiz](docs/ekran-goruntuleri/crm-10-canli-analiz.png) |

| Beceri bulutu | Aday yaşam döngüsü |
|---|---|
| ![CRM beceri bulutu](docs/ekran-goruntuleri/crm-08-beceri-bulutu.png) | ![CRM yaşam döngüsü](docs/ekran-goruntuleri/crm-07-yasam-dongusu.png) |

Tüm ekranlar: [Ekran görüntüleri klasörü](docs/ekran-goruntuleri)

## Hızlı kurulum

Proje Windows 10/11 üzerinde yerel olarak çalıştırılabilir. Demo ortamı, API anahtarına ihtiyaç duymadan ürün ve entegrasyon akışını incelemeye olanak tanır.

### Ön koşullar

- Windows 10 veya 11
- [Python 3.12](https://www.python.org/downloads/) (Python Launcher ile birlikte)
- İlk bağımlılık kurulumu için internet bağlantısı
- Chrome eklentisini kullanmak için Google Chrome
- PDF üretimi için isteğe bağlı Pango ([MSYS2](https://www.msys2.org/) UCRT64 üzerinden: `pacman -S mingw-w64-ucrt-x86_64-pango`)

### 1. Kurulum

```powershell
git clone https://github.com/emirfurkanbaykal/hirelign-ybs3159-final.git
cd hirelign-ybs3159-final
.\KURULUM.cmd
```

ZIP teslimi üzerinden çalıştırılıyorsa arşivi çıkartıp proje ana klasöründeki `KURULUM.cmd` dosyasını açmak yeterlidir. Kurulum, iki Python sanal ortamını ve bağımlılıkları hazırlar; gerekli yerel ortam değişkenlerini ayrı dosyalarda oluşturur.

### 2. Güvenli demo ortamı

```powershell
.\DEMO.cmd
```

| Bileşen | Yerel adres |
|---|---|
| Web sitesi | [http://localhost:8000/](http://localhost:8000/) |
| Aday paneli | [http://localhost:8000/panel/](http://localhost:8000/panel/) |
| CRM | [http://127.0.0.1:8020/crm/](http://127.0.0.1:8020/crm/) |

**Aday paneli demo erişimi**

- Kullanıcı adı: `demo`
- Parola: `Hirelign-Sunum-2026` — yalnızca yerel ve geçici demo hesabı içindir.

**CRM demo erişimi:** Yönetici, destek ve pazarlama hesapları ilk başlatmada oluşturulur. Giriş bilgileri `crm/local_data/demo.txt` dosyasından alınabilir.

**Örnek senaryo:** [Örnek CV ve ilan metinleri](uygulama/docs/frontend/demo/) ile CV yükleyin, bilgileri onaylayın, bir ilan metniyle analiz başlatın ve sonucun CRM panelinde güncellenmesini izleyin. Demo modu model yanıtlarını kontrollü örneklerle sunar; arayüz, skor hesaplama ve CRM entegrasyonu çalışır.

### 3. Chrome eklentisini kurma

1. Paneldeki **Eklentiyi kur** adımını kullanın veya [hazır eklenti paketini](uygulama/web/downloads/hirelign-eklenti.zip) bir klasöre çıkartın.
2. Chrome'da `chrome://extensions` sayfasını açın.
3. Geliştirici modunu etkinleştirin ve **Paketlenmemiş öğe yükle** ile çıkarılan klasörü seçin.
4. Bir ilan sayfasında Hirelign simgesini kullanarak aday panelindeki hesabınızla giriş yapın.

### 4. OpenAI API ile çalışma

Gerçek model istekleri için kendi OpenAI API anahtarınızı ve uygun hesap bakiyenizi kullanın.

1. `API-AYARLA.cmd` ile API anahtarını girin veya `uygulama/.env` dosyasındaki `OPENAI_API_KEY` alanını yapılandırın.
2. Yerel sistemi başlatın:

```powershell
.\DURDUR.cmd
.\BASLAT.cmd
```

3. Aday panelinden hesap oluşturun. Yerel e-posta doğrulama bağlantısına `EPOSTA-BAGLANTISI.cmd` ile ulaşabilirsiniz. Alternatif olarak komut satırından deneme hesabı oluşturabilirsiniz:

```powershell
cd uygulama
.\.venv\Scripts\python.exe -m scripts.create_user --username deneme --quota 5000000
cd ..
```

4. CV ve ilan analizi akışını başlatın. Yapılandırılabilir model seçenekleri [uygulama/.env.example](uygulama/.env.example) dosyasında yer alır.

Sistemi kapatmak için proje kökünde `DURDUR.cmd` dosyasını çalıştırın.

<details>
<summary>Sorun giderme</summary>

| Durum | Çözüm |
|---|---|
| Sanal ortam bulunamadı | Önce `KURULUM.cmd` çalıştırın. |
| 8000 veya 8020 portu kullanımda | `DURDUR.cmd` ile mevcut Hirelign süreçlerini durdurun ve portları kontrol edin. |
| API anahtarı veya kota hatası | OpenAI ayarlarını ve hesap bakiyesini kontrol edip sistemi yeniden başlatın. |
| PDF indirilemiyor | Pango'yu kurun ve sistemi yeniden başlatın. |
| CV içeriği okunamıyor | Taranmış görsel yerine metin içeren bir PDF kullanın. |

</details>

## Test ve kalite güvencesi

Proje teslim sürümünün test raporundaki başarılı kontroller:

| Test alanı | Başarılı kontrol |
|---|---:|
| Backend ve analiz motoru | 9.821 |
| Web paneli | 115 |
| Chrome eklentisi | 442 |
| CRM | Kontrol senaryoları başarılı |

Uçtan uca demo senaryosunda CV yükleme, ilan analizi, skor üretimi, CRM olay aktarımı ve PDF oluşturma süreçleri değerlendirilmiştir.

Test kapsamı, ortam gereksinimleri ve tekrar çalıştırma komutları [test raporunda](docs/test-raporu.md) yer almaktadır.

## Veritabanı ve sentetik veri

CRM demo senaryoları 800 sentetik aday ve bunların örnek etkileşim kayıtlarıyla oluşturulmuştur. Veriler gerçek kullanıcı veya pazar istatistiği değildir. Sentetik kayıtlar veri modelinde işaretlenir ve arayüzde filtrelenebilir.

- [CRM veritabanı şeması](crm/database/schema.sql)
- [ER diyagramı](crm/database/er-diagram.png)
- [Sentetik veri üreticisi](crm/database/generator.cjs)
- [Sentetik veri seti](crm/database/seed.json)
- [Motor veritabanı migrasyonları](uygulama/migrations/versions)
- [Veritabanı ve sentetik veri dokümantasyonu](docs/veritabani-ve-sentetik-veri.md)

## Veri güvenliği

- Ortam ayarları `.env.example` üzerinden paylaşılır; gerçek anahtarlar ve yerel ortam dosyaları sürüm kontrolü dışında tutulur.
- Demo hesapları ve aday verileri yalnızca yerel, sentetik test senaryoları için hazırlanmıştır.
- Kaydedilen CV verisi şifreli saklanır. Kaynak CV PDF'i kalıcı olarak saklanmaz.
- CRM entegrasyonu için olay özetleri aktarılır; CV'nin tamamı, hesap e-postası ve ilan metni aktarılmaz.
- Canlı model kullanımında analiz için gereken CV ve ilan verileri OpenAI API üzerinden işlenir.

Ayrıntılar: [Hukuki uyum dokümantasyonu](uygulama/docs/hukuki-uyum.md)

## Repository yapısı

```text
hirelign-ybs3159-final/
├── uygulama/
│   ├── app/             # FastAPI motoru ve yapay zekâ servisleri
│   ├── site/            # Three.js tanıtım sitesi ve marka varlıkları
│   ├── web/             # Aday paneli ve hazır eklenti paketi
│   ├── extension/       # Chrome eklentisi kaynak kodları
│   ├── migrations/      # Motor veritabanı migrasyonları
│   ├── scripts/         # Demo ve yardımcı komutlar
│   └── tests/           # Motor ve entegrasyon testleri
├── crm/
│   ├── backend/         # CRM API ve iş kuralları
│   ├── crm/             # CRM web arayüzü
│   ├── database/        # Şema, ER diyagramı ve sentetik veri
│   └── docs/            # CRM teknik belgeleri
├── docs/
│   ├── ekran-goruntuleri/
│   ├── istem-kitapcigi.md
│   ├── istem-kitapcigi.pdf
│   └── ...              # Proje mimarisi, veri ve test belgeleri
├── KURULUM.cmd
├── DEMO.cmd
├── BASLAT.cmd
├── DURDUR.cmd
└── README.md
```

## Proje dokümantasyonu

| Belge | İçerik |
|---|---|
| [CO-STAR istem kitapçığı (PDF)](docs/istem-kitapcigi.pdf) | Üretici yapay zekâ, tasarım, araştırma ve geliştirme istemleri |
| [CO-STAR istem kitapçığı (Markdown)](docs/istem-kitapcigi.md) | Repository içinde okunabilir istem kayıtları |
| [Sistem mimarisi](docs/mimari.md) | Bileşenler ve veri akışı |
| [CRM özeti](docs/crm-ozeti.md) | Segmentler, roller ve operasyonel süreçler |
| [KPI tanımları](crm/docs/kpi-tanimlari.md) | CRM metrikleri ve hesaplama yöntemleri |
| [Veritabanı ve sentetik veri](docs/veritabani-ve-sentetik-veri.md) | Veri modeli ve üretim yöntemi |
| [Test raporu](docs/test-raporu.md) | Test senaryoları ve sonuçları |

## Ekip ve görev dağılımı

| Ekip üyesi | Görev |
|---|---|
| Yağmur Korkut | Front-end, video üretimi |
| Sena Nur Büyükkeleş | Front-end, video üretimi |
| Melisa Yıldırım | Front-end, video üretimi |
| Öykü Nacioğlu | Back-end |
| Emir Furkan Baykal | Front-end, CRM |
| Yusuf Apaydın | Back-end |

## Tanıtım filmi

[Hirelign Startup Lansman Filmi — YouTube](https://youtu.be/OmzJj4sM_lk)

---

<p align="center"><strong>Hirelign · Cookiez</strong><br>YBS3159 · 2026</p>
