# Hirelign: frontend teslim paketi

Bu klasör, Hirelign'ın arayüzünü yeniden yazacak ekip içindir (ör. React/Vite ile, GPT
yardımıyla). Backend hazır ve test edilmiş durumda: arayüz yalnızca HTTP API'yi çağırır. Bu
rehberdeki "değişmez kurallar" hukuki yükümlülüklerden gelir. Tasarım tamamen size kalmış, ama
bu kurallar esnetilemez.

| Dosya | Ne işe yarar |
|-------|--------------|
| `README.md` | Bu rehber: kurulum, akış, değişmez kurallar, teslim kontrol listesi |
| `api.md` | Her uç nokta: ne gönderilir, ne döner, hangi ekranda kullanılır |
| `openapi.json` | Makinenin okuyacağı API sözleşmesi (koddan üretilir; TypeScript tipleri buradan çıkar) |
| `hata-kodlari.md` | Tüm hata kodları ve HTTP durumları (koddan üretilir) |
| `ornekler/*.json` | Gerçek sunucudan alınmış örnek cevaplar (demo modunda) |
| `ekranlar/*.jpg` | Mevcut arayüzün (`web/`) ekran görüntüleri: referans, kopyalamak zorunlu değil |
| `demo/` | Demo için örnek CV (PDF) ve üç örnek ilan (kırmızı, sarı, yeşil) |
| `gpt-baglam.md` | GPT'ye ilk mesaj olarak verilecek hazır bağlam |

## 1. Çalıştırma (5 dakika)

Gereken: Python 3.10+, Node 18+ (yalnızca kendi arayüzünüz için).

```powershell
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m scripts.demo_server   # http://localhost:8000
```

**Demo modu** gerçek sunucudur (hesaplar, rıza, skor, trafik ışığı, PDF, kayıtlı CV). Yalnızca
yapay zekâ modeli sahte, sabit cevaplar veren bir modelle değiştirilmiştir. Bu yüzden OpenAI
anahtarı gerekmez, ücret çıkmaz, internet gerekmez ve cevapların şekli üretimdekiyle birebir
aynıdır.

- Kullanıcı: `demo`, şifre: `Hirelign-Sunum-2026`
- Mülakat soru havuzu gerçektir (8 kategori, 80 soru). "Yapay zekâyla yeni soru yaz" ve geri bildirim demoda sabit cevaplar verir. Python, SQL ve AWS sayfalarında uydurma bir "Sponsorlu" örnek kart görünür.
- İşler sayfası internetsiz çalışır: filtre ne olursa olsun aynı dört demo ilanı bulunur
  (yeşil, yeşil, sarı, kırmızı).
- Ne yüklerseniz yükleyin, CV her zaman örnek CV olarak okunur. En sorunsuz sonuç için
  `demo/ornek-cv.pdf` dosyasını yükleyin.
- İlan metni şöyle okunur: içinde **React** geçen ilan KIRMIZI, **7 years** isteyen ilan SARI,
  **vb.** yazan Türkçe ilan seçenekli beceri ve bölüm şartı içerir, diğer her ilan YEŞİL sonuç
  verir. Hazır metinler `demo/ilan-*.txt` dosyalarında.
- Veritabanı her açılışta sıfırdan kurulur.
- Mevcut referans arayüzü http://localhost:8000 adresinde görebilirsiniz.

Kendi arayüzünüzü ayrı bir port'ta çalıştırıyorsanız (Vite: 5173, Next: 3000) demo sunucusu bu
iki adrese CORS izni zaten verir. Başka bir port kullanacaksanız:
`$env:CORS_ALLOWED_ORIGINS="http://localhost:4200"; python -m scripts.demo_server`

Gerçek modelle çalıştırmak için `.env` dosyasına `OPENAI_API_KEY` yazıp
`uvicorn app.main:app` komutunu çalıştırın (kök `README.md` dosyasına bakın). Bu modda yalnızca
**örnek veri** kullanın: gerçek CV yüklemeden önce `docs/hukuki-uyum.md` dosyasındaki şartlar
yerine getirilmelidir.

TypeScript tipleri:
`npx openapi-typescript docs/frontend/openapi.json -o src/api/schema.ts`

## 2. Kullanıcı akışı (ekranlar)

```
[Çerez/saklama bildirimi] → [Giriş / Kayıt / Google] → [Açık rıza] → 1 CV yükle → 2 CV'yi kontrol et
   → 3 İlan eşleşmesi (skor + trafik ışığı) → 4 Sonuç (uyarlanmış CV, ön yazı, PDF)
Her ekranda: Gizlilik ve Veri (verilerimin kopyası, çerez ayarları, hesabımı sil)
Ek ekranlar: İşler (filtre, Beğendiklerim, Başvurduklarım), Mülakat çalışma sayfası (kategori
havuzu; analizden kısayol), Planlar,
Biz kimiz, İş uyarısı (e-posta), Kayıtlı CV
```

| # | Ekran | Uç noktalar | Görsel |
|---|-------|-------------|--------|
| 0 | Saklama bildirimi | `GET /api/v1/legal` | `ekranlar/00-cerez-bildirimi.jpg` |
| 1 | Giriş, kayıt, şifre sıfırlama, Google | `GET /api/v1/auth/config`, `POST /api/v1/auth/login`, `/signup`, `/verify`, `/resend`, `/forgot`, `/reset`, `/google` | `01-giris.jpg` |
| 2 | Açık rıza | `GET/PUT /api/v1/consent/me` | `02-acik-riza.jpg` |
| 3 | CV yükle | `POST /api/v1/cv/parse`, `GET /api/v1/vault/cv/status`, `GET /api/v1/vault/cv` | `03-cv-yukle.jpg` |
| 4 | CV'yi kontrol et ve düzenle | (yalnızca istemci tarafında; API çağrısı yok) | `04-cv-kontrol.jpg` |
| 5 | İlan eşleşmesi | `POST /api/v1/match/analyze`, `POST /api/v1/jobs/search` | `05`, `06`, `07`, `14-secenekli-ilan.jpg` |
| 6 | Sonuç | `POST /api/v1/match/optimize`, `POST /api/v1/cv/render` | `08-sonuc.jpg`, `09-on-yazi.jpg` |
| 7 | Gizlilik ve Veri | `GET /api/v1/users/me/export`, `DELETE /api/v1/users/me` | `10-gizlilik-ve-silme.jpg` |
| 8 | Planlar | `GET /api/v1/auth/me` (`plan`) | `11-planlar.jpg` |
| 10 | Profilim | `GET /api/v1/users/me`, `GET /api/v1/usage/me`, `POST /api/v1/auth/password` + gizlilik kartı | `13-profil.jpg` |
| 11 | CV sihirbazı ("CV'm yok") | yalnızca istemci; sonda `POST /api/v1/cv/render` (PDF) | `12-cv-sihirbazi.jpg` |
| 12 | İşler | `POST /api/v1/jobs/search` (filtreler), `GET/PUT/DELETE /api/v1/vault/jobs`, `DELETE /api/v1/users/me/saved-jobs` | `15-isler.jpg`, `16-basvurduklarim.jpg` |
| 13 | Mülakat çalışma sayfası: kategoriler, sorular, sponsor kartı | `GET /api/v1/interview/pool`, `GET /api/v1/interview/pool/{category}`, `POST /api/v1/interview/more`, `POST /api/v1/interview/feedback` | `18-mulakat.jpg`, `19-mulakat-sorulari.jpg` |
| 14 | Analizden mülakat kısayolu (eksik beceriye göre) | istemcide eşleştirme (`aliases`), sunucuya veri gitmez | `20-mulakat-kisayolu.jpg` |
| 9 | Kayıtlı CV ve iş uyarısı | `PUT/GET /api/v1/vault/cv`, `PUT/GET /api/v1/vault/alert` (`hours`: arama saatleri), `POST /api/v1/vault/alert/run`, `POST /api/v1/vault/alert/seen`, `DELETE /api/v1/users/me/saved-cv`, `DELETE /api/v1/users/me/alert` | 05'in altında, `21-ilan-uyarisi.jpg`, `22-simdi-ilan-bul.jpg` |

Her uç noktanın ayrıntısı `api.md` dosyasında.

## 3. Değişmez kurallar (hukuk ve güvenlik)

Bu maddeler KVKK/GDPR ve güvenlik gerekçelidir. Her biri teslim kontrol listesinde (bölüm 5)
tek tek kontrol edilecek.

1. **Rıza kapısı.** Kullanıcı rıza vermeden CV yükleme, ilan analizi veya iş arama ekranı
   gösterilmez. Rıza ekranındaki iki kutu (işleme ve yurt dışına aktarım) **boş başlar**, ikisi
   de işaretlenmeden "Devam" butonu aktif olmaz. Gönderilen `policy_version` değeri
   `GET /consent/me` cevabındaki `active_policy_version` ile aynı olmalı. Sunucu da kontrol
   eder: rıza yoksa `403 consent_required` döner. Bu durumda arayüz rıza ekranına dönmeli.
2. **Aydınlatma metni girişten önce okunabilir olmalı.** Veri sorumlusu bilgisini elle yazmayın,
   `GET /api/v1/legal` cevabından gösterin. `configured: false` ise görünür bir uyarı gösterin
   ("deneme kurulumu, gerçek CV yüklemeyin").
3. **CV ve ilan metni tarayıcıda saklanmaz.** `localStorage`, `IndexedDB`, cookie veya service
   worker önbelleği kullanılmaz; bu veriler yalnızca bellekte (uygulama durumunda) tutulur.
   Oturum anahtarı (token) yalnızca `sessionStorage`'da durur. Tema ve dil tercihi gibi bilgiler
   ancak kullanıcı bildirimde "Kabul et" dediyse `localStorage`'a yazılır ("Yalnızca gerekli"
   seçeneğinde yazılmaz).
4. **Dışarıdan kaynak yüklenmez.** Analitik, reklam, Google Fonts, CDN, hata izleme (Sentry vb.)
   eklenmez. Tek istisna Google ile giriş betiğidir
   (`https://accounts.google.com/gsi/client`). Bu betik de yalnızca kullanıcı "Google ile devam
   et" butonuna bastıktan sonra yüklenir. Fontlar ve ikonlar projeyle birlikte paketlenir.
   `web/index.html` dosyasındaki Content-Security-Policy kuralını aynen uygulayın.
5. **CV içeriği loglanmaz.** `console.log` ile CV, ilan metni veya token yazdırılmaz.
6. **Hesap silme ve veri kopyası her zaman erişilebilir olmalı.** Bunlar rıza kapısının arkasına
   konmaz. Silme iki adımlıdır: önce "Hesabımı sil", sonra açık bir uyarı ve yan yana "Vazgeç"
   ile "Evet, her şeyi sil". Yıkıcı buton kırmızıdır ve başka hiçbir buton kırmızı değildir.
   "Verilerimin bir kopyasını indir" butonu `GET /users/me/export` cevabını JSON dosyası olarak
   indirir.
7. **Trafik ışığı anlamı değiştirilmez.**
   - Rengi `decision.color_code` alanından alın: `RED`, `YELLOW` veya `GREEN`.
   - Optimize butonunu `optimization_allowed` alanına göre gösterin, renge göre değil. RED
     durumunda da ilana özel CV hazırlanır; eksik becerilerin CV'ye eklenmediği söylenir.
   - `decision.user_message` metnini **olduğu gibi** gösterin; kısaltmayın, yeniden yazmayın.
   - `decision.borderline` değeri `"up"` veya `"down"` ise skorun yanına "sınırda" ibaresi
     ekleyebilirsiniz (mesaj bunu zaten söylüyor).
   - Kırmızı, sarı ve yeşil renkleri yalnızca trafik ışığı için kullanın (tek istisna: silme
     butonu kırmızıdır); diğer arayüz öğelerinde bu renkler olmaz.
8. **CV'ye kullanıcının söylemediği hiçbir şey eklenmez.** Eksik beceriler yalnızca kullanıcı
   kutuyu kendisi işaretlerse ("Bu beceriye sahibim") eklenir. Kutular boş başlar. İşaretlenen
   beceriler `skills.user_attested` alanına, diller `skills.user_attested_languages` alanına
   yazılır (`web/js/flow.js` içindeki `confirmSkills` ve `confirmLanguages` fonksiyonlarına
   bakın). Sonra analiz yeniden yapılır.
9. **E-posta için ayrı onay gerekir.** İş uyarısı e-postası için kullanıcının ayrı bir kutuyu
   işaretlemesi gerekir (`email_consent`). Bu kutu boş başlar; reklam veya tanıtım içerikli
   e-posta gönderilmez.
10. **Oturum iş ortasında kesilmez.** Kullanıcı aktifken token süresi dolmadan
    `POST /api/v1/auth/refresh` çağrılır. Kullanıcı uzun süre bir şey yapmadıysa bitişe 2 dakika
    kala "Oturumu uzat" uyarısı gösterilir. Oturum yine de biterse ekrandaki çalışma (CV, ilan,
    sonuç) bellekte kalır, giriş ekranı açılır. **Aynı hesapla** tekrar girilirse çalışma geri
    gelir; başka bir hesapla girilirse çalışma silinir. Mantık `web/js/session.js` dosyasında,
    testleri `web/tests/session.test.mjs` dosyasında.
11. **Hatalar `code` alanına göre ele alınır** (`hata-kodlari.md`). Kullanıcıya yığın izi veya
    ham hata metni gösterilmez. `401` alındığında kural 10 uygulanır.
12. **Erişilebilirlik:** her girişin bir `<label>` etiketi olmalı, klavyeyle gezilebilmeli,
    odak görünür olmalı, kontrast WCAG AA düzeyinde olmalı, durum mesajları `role="status"`
    veya `role="alert"` ile verilmeli. Arayüz Türkçe ve İngilizce olmalı; iki dildeki metin
    anahtarları birebir eşleşmeli.

## 4. Buton yerleşimi (tasarım kuralı)

- Her ekranda **tek bir dolu (birincil) buton** olur: o adımda yapılacak bir sonraki iş. Diğer
  butonlar çerçeveli (ikincil) olur.
- İleri götüren buton sağda durur ve `→` işareti taşır. Geri alan veya vazgeçen buton solda
  durur.
- Yıkıcı işlem (silme) her zaman en sonda ve ayrı bir bölümde yer alır; önce "Vazgeç", sonra
  "Sil".
- CV düzenleme ekranında aksiyon çubuğu altta sabittir: solda [Değişiklikleri at], sağda
  [Kaydet] [İlan eşleşmesine geç →].
- Uzun süren işlemlerde (okuma, analiz, optimizasyon 10-60 sn sürer) buton kilitlenir ve bir
  bekleme mesajı gösterilir. İkinci tıklama ikinci bir istek göndermez.

Renk ve ölçüler mevcut tasarımdan alınabilir (`web/css/app.css` dosyasının başındaki
değişkenler: koyu ve açık tema).

## 5. Teslim kontrol listesi

Arayüz bitti sayılmadan önce şu listedeki her madde demo sunucusunda denenmiş olmalı.

- [ ] Demo kullanıcısıyla giriş, yanlış şifrede doğru mesaj (`invalid_credentials`).
- [ ] Rıza ekranı: kutular boş, ikisi işaretlenmeden "Devam" pasif, kabulden sonra CV ekranı.
- [ ] `ornek-cv.pdf` okunuyor, düzenleme ekranında alanlar dolu, değişiklik kaydedilebiliyor.
- [ ] Üç ilan için üç renk doğru görünüyor: kırmızıda da ilana özel CV hazırlanabiliyor.
- [ ] Yeşil ilanda "sınırda" (80, `borderline: "down"`) mesajı görünüyor.
- [ ] Eksik beceriyi işaretleyince skor yeniden hesaplanıyor; işaretlenmeden hiçbir şey eklenmiyor.
- [ ] Optimize: önce/sonra skoru, uyarlanmış CV, ön yazı ve PDF indirme çalışıyor.
- [ ] Verilerimin kopyası indiriliyor (JSON); hesap silme iki adımlı ve silmeden sonra giriş ekranına dönülüyor.
- [ ] Tarayıcı geliştirici araçlarında `localStorage` içinde CV veya ilan metni yok; ağ sekmesinde dışarıya istek yok.
- [ ] Türkçe ve İngilizce arayüz eksiksiz; koyu ve açık tema okunabilir.
- [ ] Klavyeyle tüm akış tamamlanabiliyor.
- [ ] 360 px genişlikte (telefon) yatay kaydırma çıkmıyor.
- [ ] "CV'm yok" sihirbazı 7 adımda bitiyor; eksik bilgide "İleri" engelleniyor; sonunda iş ilanı adımına geçiliyor.
- [ ] `ilan-secenekli.txt` ile "Seçenekli yetenekler" ve "Bölüm" görünüyor; bunlar için "sahibim" kutusu çıkmıyor.
- [ ] Profil sayfasında e-posta, plan, kullanım, şifre değiştirme (Google hesabında yok), saklananlar ve silme var.
- [ ] İşler: filtrelerle arama, kartta skor halkası ve İYİ/ORTA/ZAYIF etiketi; Beğen, Başvurdum, Gizle (geri al) çalışıyor; sekme sayıları doğru; "Analiz et" ilanı 2. adıma taşıyor.
- [ ] Eşleşme adımında (3) önce "Şimdi ilan bul" kartı var: filtreler, "İş bul" düğmesi ve sonuçlar aynı kartta; uyarı ve saklı CV olmadan çalışıyor. Uyarı kartından ayrı bir hizmet.
- [ ] İlan uyarısı: 24 saat düğmesi var (00:00-23:00, gece saatleri önerilir); en fazla 3 saat seçilebiliyor, üçüncüden sonra diğerleri kapanıyor. Anlık arama bu kartta değil, yukarıdaki ayrı "Şimdi ilan bul" kartında; uyarı ve saklı CV olmadan çalışıyor.
- [ ] Mülakat: üstteki "Mülakat" düğmesi 8 kategori kartı açıyor; kategoriye girince 10 soru, seviye filtresi ve "Yapay zekâyla yeni soru yaz" düğmesi var. Cevap yazılmadan ipuçları kapalı; "İpuçlarını göster" ile açılıyor.
- [ ] Geri bildirimde genel puan, "kaç noktayı kapsıyor", her noktanın var/yok işareti, iyi olanlar, değiştir ve daha iyi sıra görünüyor; cevaplar `localStorage`'a yazılmıyor. Yapay zekânın yazdığı sorularda "Yapay zekâ yazdı" etiketi ve uyarı var.
- [ ] Soru havuzunun üstünde "gerçek mülakat soruları değildir" uyarısı (`notice`) görünüyor; kategoride "Dayanak" yazıyor.
- [ ] Python, SQL ve AWS sayfalarında demo "Sponsorlu" kartı var; etiket her zaman görünüyor, bağlantı yeni sekmede açılıyor; kart soruların arasına karışmıyor.
- [ ] Analiz sonucunda eksik beceri bir kategoriye uyuyorsa "Python mülakatı →" gibi kısayol çıkıyor ve doğrudan o kategoriyi açıyor; uymuyorsa kart hiç çıkmıyor.
- [ ] Oturum süresi dolunca (ağ sekmesinden `/auth/refresh` çağrısını 401 döndürerek deneyin) giriş ekranı açılıyor; aynı hesapla girince CV ekranda duruyor.

## 6. Sık sorulanlar

- **Backend'de değişiklik gerekirse?** API'yi değiştirmeyin; ihtiyacı yazıp backend sorumlusuna
  iletin. Sözleşme (`openapi.json`) koddan üretilir ve bir test onu denetler.
- **Neden CV düzenleme API'ye gitmiyor?** CV yalnızca kullanıcının tarayıcısında düzenlenir ve
  her istekle birlikte (`cv` alanında) gönderilir. Sunucu CV'yi saklamaz; yalnızca kullanıcı
  "Kayıtlı CV" özelliğini açarsa şifreli olarak saklar.
- **İstek zaman aşımı?** CV okuma için 300 sn, analiz ve optimizasyon için 200 sn kullanın.
