# Hirelign

**Doğru kapıya doğru anahtarla.** Hirelign, bir adayın CV'sini iş ilanıyla karşılaştıran yapay zekâ destekli bir kariyer platformudur. Web sitesi ve Chrome eklentisi olarak çalışır. Uyum skorunu ve skoru neyin düşürdüğünü gösterir, CV'de zaten olanı öne çıkaran ilana özel bir CV hazırlar. CV'de olmayan hiçbir şeyi eklemez.

YBS3159 Final Projesi · Bandırma Onyedi Eylül Üniversitesi, Yönetim Bilişim Sistemleri

![Hirelign ana sayfa](docs/ekran-goruntuleri/web-01-ana-sayfa.png)

## Girişim

**Sorun:** Adaylar bir ilana neden uygun olup olmadıklarını bilmeden başvuruyor, her ilana aynı CV'yi gönderiyor ve çoğu zaman nedenini öğrenemiyor.

**Çözüm:**

- **Web sitesi:** Girişimi tanıtan üç boyutlu site, kayıt ve iletişim formu.
- **Web paneli:** Siteye giriş yapan adayın çalışma alanı. CV okuma, ilan arama, uyum raporu, ilana özel CV ve ön yazı, PDF, mülakat çalışması.
- **Chrome eklentisi:** Uyum skorunu ilanın kendi sayfasında gösterir.
- **CRM:** Ekibin adayları, destek taleplerini, CV inceleme isteklerini, segmentleri ve kampanya taslaklarını izlediği ekran. Panelde ya da eklentide yapılan yeni bir analiz, sayfa yenilenmeden CRM'e düşer.

Ayrı bir mobil ya da masaüstü uygulaması yoktur. Bunun yerine Chrome eklentisi geliştirildi; web sitesi ve panel telefon tarayıcısında da açılır.

Uyum skoru işe alınma olasılığı değildir. İlandaki kriterlerin CV'de ne kadar kanıtlandığını ölçer.

## Ekip ve görev dağılımı

| Ekip üyesi | Görev |
|---|---|
| Yağmur Korkut | Front-end, video üretimi |
| Sena Nur Büyükkeleş | Front-end, video üretimi |
| Melisa Yıldırım | Front-end, video üretimi |
| Öykü Nacioğlu | Back-end |
| Emir Furkan Baykal | Front-end, CRM |
| Yusuf Apaydın | Back-end |

## Bağlantılar

| | |
|---|---|
| Tanıtım videosu | [Hirelign Startup Lansman Filmi (YouTube)](https://youtu.be/OmzJj4sM_lk) |
| Canlı web sitesi ve CRM | Yok. Proje yerelde çalışır, kurulum aşağıda. |
| İstem kitapçığı (CO-STAR) | [docs/istem-kitapcigi.md](docs/istem-kitapcigi.md) |

## Çalıştırma (Windows)

### Gerekenler

- Windows 10 veya 11
- [Python 3.12](https://www.python.org/downloads/) (`py -3.12 --version` ile kontrol edilir)
- İlk kurulumda internet
- Gerçek yapay zekâ için bir OpenAI API anahtarı ve bakiyesi. Demo için gerekmez.
- PDF indirmek için Pango, isteğe bağlı: [MSYS2](https://www.msys2.org/) kurulduktan sonra MSYS2 UCRT64 penceresinde `pacman -S mingw-w64-ucrt-x86_64-pango`. Pango yoksa yalnızca PDF indirme çalışmaz.

### 1. Kurulum (bir kez)

```powershell
git clone <bu deponun adresi>
cd hirelign-ybs3159-final
.\KURULUM.cmd
```

ZIP ile çalışıyorsanız klasörü çıkarıp `KURULUM.cmd` dosyasına çift tıklayın. İki sanal ortamı kurar, `.env` dosyalarını rastgele yerel anahtarlarla oluşturur. Birkaç dakika sürer.

### 2A. Demo: anahtarsız ve ücretsiz

```powershell
.\DEMO.cmd
```

Web sitesi `http://localhost:8000/`, CRM `http://127.0.0.1:8020/crm/` adresinde açılır. Yapay zekâ yanıtları önceden yazılmıştır; skor, arayüz, PDF ve CRM bağlantısı gerçek koddur.

- **Web paneli** (`http://localhost:8000/panel/`)**:** kullanıcı adı `demo`, şifre `Hirelign-Sunum-2026`. Yalnızca bu geçici demo veritabanında geçerlidir.
- **CRM:** kurulumda rastgele üretilen hesaplar `crm/local_data/demo.txt` dosyasındadır (yönetici, destek, pazarlama).
- **Denenecek dosyalar:** `uygulama/docs/frontend/demo/` içindeki `ornek-cv.pdf` ve dört ilan metni. Demo hangi CV yüklenirse yüklensin bu örnek CV'yi okumuş gibi davranır.

### 2B. Gerçek yapay zekâ: kendi OpenAI anahtarınızla

1. `API-AYARLA.cmd` dosyasını açıp anahtarı girin ya da `uygulama/.env` dosyasındaki `OPENAI_API_KEY=` satırına yazın. Anahtar yalnızca bu bilgisayarda kalır; `.env` Git'e girmez.
2. Çalıştırın:

```powershell
.\DURDUR.cmd
.\BASLAT.cmd
```

3. Bir hesap açın. En kısa yol, e-posta doğrulaması istemeyen ve kotası yüksek bir deneme hesabıdır. Komut şifreyi sizden ister:

```powershell
cd uygulama
.\.venv\Scripts\python.exe -m scripts.create_user --username deneme --quota 5000000
cd ..
```

   Panelden normal kayıt da olunur. Yerelde e-posta gönderilmez; doğrulama bağlantısını `EPOSTA-BAGLANTISI.cmd` açar. Normal hesabın aylık kotası 100.000 token'dır.

4. `http://localhost:8000/panel/` adresinde giriş yapın, metinli bir CV PDF'i yükleyin, okunan bilgileri kontrol edip kaydedin. Ardından **İlan metni yapıştır** ile bir ilanı analiz edin. Sonuç açık olan CRM ekranına kendiliğinden düşer.

Bu modda OpenAI istekleri ücretlidir. Kullanılan modellerin adı `uygulama/.env.example` içindedir ve `uygulama/.env` dosyasından değiştirilebilir. Web'de ilan araması ile yazım modeli, anahtarınızın bu modellere erişimi olmasını gerektirir.

### Durdurma

```powershell
.\DURDUR.cmd
```

### Sorun giderme

| Belirti | Çözüm |
|---|---|
| "Sanal ortam bulunamadı" | Önce `KURULUM.cmd` çalıştırın. |
| 8000 ya da 8020 dolu | `DURDUR.cmd` çalıştırın. Port başka bir programdaysa onu kapatın; başlatıcı yabancı programa dokunmaz. |
| Analiz "anahtar" ya da "kota" hatası veriyor | OpenAI anahtarını ve hesap bakiyesini kontrol edin, sonra yeniden başlatın. |
| PDF indirilmiyor | Pango'yu kurun (yukarıda), sonra yeniden başlatın. |
| CV okunmuyor | Taranmış görüntü değil, metin içeren bir PDF kullanın. |

### Chrome eklentisi

1. Paneldeki **Eklentiyi kur** adımından ya da `uygulama/web/downloads/hirelign-eklenti.zip` dosyasından eklentiyi alıp bir klasöre çıkarın.
2. Chrome'da `chrome://extensions` adresini açın, **Geliştirici modu**'nu açın, **Paketlenmemiş öğe yükle** ile klasörü seçin.
3. Bir ilan sayfasında Hirelign simgesine basıp aynı hesapla giriş yapın.

## Ekran görüntüleri

Görüntülerdeki aday, ilan ve CRM kayıtları kurgudur.

### Web sitesi: masaüstü ve mobil

| İletişim | Ne yapıyoruz? | Mobil |
|---|---|---|
| ![İletişim](docs/ekran-goruntuleri/web-04-iletisim.png) | ![Ne yapıyoruz](docs/ekran-goruntuleri/web-02-ne-yapiyoruz.png) | <img src="docs/ekran-goruntuleri/web-mobil-01-ana-sayfa.png" alt="Mobil ana sayfa" width="180"> |

### Yapay zekâ destekli web paneli ve Chrome eklentisi

| CV kontrolü | Panel |
|---|---|
| ![CV kontrolü](docs/ekran-goruntuleri/uygulama-03-cv-kontrol.png) | ![Panel](docs/ekran-goruntuleri/uygulama-07-panel.png) |

| Uyum raporu | İlan sayfasındaki eklenti |
|---|---|
| ![Uyum raporu](docs/ekran-goruntuleri/uygulama-05-uyum-raporu.png) | ![Eklenti](docs/ekran-goruntuleri/eklenti-01-ilan-sayfasi.png) |

### Web paneli: telefon tarayıcısında

<img src="docs/ekran-goruntuleri/mobil-01-panel.png" alt="Mobil panel" width="220"> <img src="docs/ekran-goruntuleri/mobil-04-ilan-yapistir.png" alt="Mobil ilan yapıştırma" width="220"> <img src="docs/ekran-goruntuleri/mobil-03-mulakat.png" alt="Mobil mülakat" width="220">

### CRM

| Genel bakış | Panelden canlı düşen analiz |
|---|---|
| ![CRM genel bakış](docs/ekran-goruntuleri/crm-01-genel-bakis.png) | ![Canlı analiz](docs/ekran-goruntuleri/crm-10-canli-analiz.png) |

| Beceri bulutu | Gelen kutusu |
|---|---|
| ![Beceri bulutu](docs/ekran-goruntuleri/crm-08-beceri-bulutu.png) | ![Gelen kutusu](docs/ekran-goruntuleri/crm-04-gelen-kutusu.png) |

Tamamı: [docs/ekran-goruntuleri](docs/ekran-goruntuleri)

## Klasörler

```text
uygulama/              Web sitesi, web paneli, Chrome eklentisi ve back-end
  app/                 Back-end: FastAPI, skorlama, yapay zekâ servisleri
  site/                Tanıtım web sitesi (Three.js)
  web/                 Aday paneli
  extension/           Chrome eklentisi (TypeScript, React)
  migrations/          Veritabanı şeması (Alembic, 001–013)
  tests/               Back-end testleri
crm/                   CRM
  backend/ crm/        Sunucu ve ekran
  database/            schema.sql, ER diyagramı, sentetik veri ve üreticisi
docs/                  Proje belgeleri, istem kitapçığı, ekran görüntüleri
```

| Belge | İçerik |
|---|---|
| [docs/mimari.md](docs/mimari.md) | Sistem parçaları ve veri akışı |
| [docs/veritabani-ve-sentetik-veri.md](docs/veritabani-ve-sentetik-veri.md) | Şema, sentetik veri üretimi |
| [docs/crm-ozeti.md](docs/crm-ozeti.md) | CRM sayfaları, segmentler, roller |
| [docs/test-raporu.md](docs/test-raporu.md) | Çalıştırılan testler ve sonuçları |
| [crm/docs/kpi-tanimlari.md](crm/docs/kpi-tanimlari.md) | KPI sözlüğü |
| [uygulama/docs/hukuki-uyum.md](uygulama/docs/hukuki-uyum.md) | KVKK/GDPR durumu |

## Teknolojiler

| Parça | Kullanılanlar |
|---|---|
| Back-end | Python 3.12, FastAPI, SQLAlchemy, Alembic, Pydantic |
| Yapay zekâ | OpenAI API: metin modelleri, `text-embedding-3-small`, web araması |
| Veritabanı | SQLite (yerel); PostgreSQL destekli |
| Web ve panel | HTML, CSS, JavaScript, Three.js |
| Eklenti | TypeScript, React, WXT |
| PDF | pdfplumber (okuma), WeasyPrint (üretim) |
| Test | pytest, Vitest, Node test runner, Playwright |

## Güvenlik ve veri

- Depoda API anahtarı, şifre, `.env` ya da veritabanı dosyası yoktur. Ayar örnekleri `uygulama/.env.example` ve `crm/.env.example` dosyalarındadır. Demo şifresi herkese açıktır ve yalnızca geçici demo veritabanında işe yarar.
- CRM'deki 800 aday sentetiktir ve "Sentetik" etiketi taşır. Buradaki sayılar gerçek kullanıcı ya da pazar verisi değildir.
- Gerçek modda CV ve ilan metni işlenmek üzere OpenAI'a gönderilir. Kaydedilen CV yerel veritabanında şifreli tutulur, PDF saklanmaz. CRM'e CV'nin kendisi ve ilan metni gitmez.

## Bilinen sınırlar

- Yalnızca yerelde çalışır; canlı sunucuya kurulmamıştır. Başlatma dosyaları Windows içindir.
- CRM kampanya göndermez, taslak hazırlar.
- Aday rızasını geri aldığında CRM'deki adı kendiliğinden silinmez; hesabını sildiğinde silinir.
- Yapay zekâ bir CV'yi ya da ilanı yanlış okuyabilir. Bu yüzden okunan CV kaydedilmeden önce kullanıcıya gösterilir.
