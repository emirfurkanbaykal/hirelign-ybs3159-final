# GPT için hazır bağlam

Yeni bir sohbet açın. Bu klasördeki `README.md`, `api.md`, `hata-kodlari.md`, `openapi.json`
dosyalarını ve `ornekler/` klasöründeki birkaç JSON'u (`analyze-yesil.json`,
`analyze-kirmizi.json`, `optimize.json`, `cv-parse.json`) sohbete ekleyin. Sonra aşağıdaki
çizgiler arasındaki metni ilk mesaj olarak yapıştırın. Ekran görüntülerini (`ekranlar/`)
gerektikçe ekleyin.

---

Sen kıdemli bir frontend geliştiricisisin. "Hirelign" adlı bir kariyer karar asistanının web
arayüzünü yazacağız. Backend hazır ve değişmeyecek: FastAPI ile yazılmış bir HTTP API. Ekte
API sözleşmesi (`openapi.json`), uç nokta rehberi (`api.md`), hata kodları (`hata-kodlari.md`),
proje kuralları (`README.md`) ve gerçek cevap örnekleri var. Bunlar tek doğru kaynaktır: ekte
olmayan bir alan, uç nokta veya davranış uydurma. Emin olmadığın bir şey olursa bana sor.

**Ürün:** Kullanıcı CV'sini (PDF) yükler. Sistem CV'yi okur, kullanıcı kontrol edip düzeltir. Bir
iş ilanı yapıştırır ve 0-100 arası bir uyum skoru ile bir trafik ışığı alır (kırmızı: başvurma,
sarı: dikkatli başvur, yeşil: güçlü eşleşme). Kırmızı değilse CV ilana göre dürüstçe uyarlanır
(uydurma yok), bir ön yazı yazılır ve ATS uyumlu bir PDF indirilir. Türkiye'de KVKK'ya tabi
gerçek bir ürün gibi davranıyoruz.

**Teknik tercih:** React 18 + Vite + TypeScript. Tipleri `openapi.json`'dan üret
(`openapi-typescript`). Durum yönetimi için React state/context yeterli. Çalışma anında dış
kaynaktan hiçbir şey yükleme: CDN, Google Fonts, analitik, hata izleme yok. Tailwind
kullanacaksan yalnızca derleme zamanında. Fontları ve ikonları paketle. Bileşen kütüphanesi
kullanırsan uzak kaynak yüklemediğinden emin ol.

**Değişmez kurallar** (README bölüm 3'te ayrıntıları var; hiçbirini esnetme):
1. Rıza verilmeden CV, ilan ve iş arama ekranları açılmaz. Rıza ekranındaki iki onay kutusu boş
   başlar ve "Devam" ancak ikisi de işaretlenince aktif olur. Gönderilen `policy_version` değeri
   sunucunun `active_policy_version` değeriyle aynıdır.
2. Aydınlatma metnindeki veri sorumlusu bilgisi elle yazılmaz, `GET /api/v1/legal` cevabından
   gelir. `configured: false` ise "deneme kurulumu" uyarısı gösterilir.
3. CV ve ilan metni yalnızca bellekte tutulur: `localStorage`, `IndexedDB` veya cookie yok.
   Token yalnızca `sessionStorage`'da durur. Tema ve dil tercihi ancak kullanıcı saklama
   bildiriminde "Kabul et" derse `localStorage`'a yazılır.
4. Dış kaynak yalnızca Google ile giriş betiğidir (`https://accounts.google.com/gsi/client`) ve
   o da kullanıcı butona bastıktan sonra yüklenir. Content-Security-Policy kuralı README'deki
   gibidir.
5. CV, ilan metni veya token `console`'a yazılmaz.
6. "Verilerimin kopyasını indir" ve iki adımlı "Hesabımı sil" her zaman erişilebilirdir; rıza
   kapısının arkasına konmaz. Kırmızı renk yalnızca silme butonunda kullanılır.
7. Trafik ışığı: renk `decision.color_code` alanından gelir, optimize butonunu
   `optimization_allowed` belirler, `decision.user_message` metni olduğu gibi gösterilir.
   `decision.borderline` doluysa "sınırda" etiketi eklenir. Kırmızı, sarı ve yeşil renkler
   trafik ışığı ve silme butonu dışında hiçbir öğede kullanılmaz.
8. CV'ye kullanıcının işaretlemediği hiçbir beceri eklenmez. Eksik beceri kutuları boş başlar.
   İşaretlenen beceriler `skills.technical_skills` ve `skills.user_attested` alanlarına eklenir,
   sonra analiz yeniden yapılır.
9. E-posta uyarısı için ayrı bir onay kutusu (`email_consent`) vardır ve boş başlar.
10. Hatalar `code` alanına göre ele alınır; ham hata metni veya yığın izi gösterilmez,
    `request_id` "destek kodu" olarak gösterilir. Oturum iş ortasında kesilmez: kullanıcı
    aktifken `POST /api/v1/auth/refresh` ile token yenilenir, uzun süre bir şey yapmadıysa
    bitişe 2 dakika kala uyarı gösterilir. `401` gelirse ekrandaki çalışma bellekte kalır ve
    giriş ekranı açılır; aynı hesapla girilince çalışma geri gelir, başka hesapla girilirse
    silinir (`web/js/session.js` mantığını aynen uygula).
11. WCAG AA: her girişin bir etiketi olur, klavyeyle gezilebilir, odak görünür, durum mesajları
    `role="status"` veya `role="alert"` ile verilir. Arayüz Türkçe ve İngilizce, koyu ve açık
    tema destekler.

**Buton yerleşimi:** her ekranda tek bir dolu (birincil) buton olur ve bu, bir sonraki adımdır.
İleri götüren buton sağda durur ve `→` taşır; geri alan veya vazgeçen buton solda durur. Silme
her zaman en sonda ve ayrı bir bölümdedir, önce "Vazgeç" gelir. Uzun işlemlerde (10-60 sn)
buton kilitlenir ve bekleme mesajı gösterilir. CV düzenleme ekranında altta sabit bir çubuk
vardır: [Değişiklikleri at] ... [Kaydet] [İlan eşleşmesine geç →].

**Tasarım değişkenleri** (mevcut tasarım; istersen yenilerini öner):
- Koyu tema: arka plan `#0b1030` → `#1a1650` gradyan; kart `rgba(255,255,255,.07)`; metin
  `#e8eeff`; soluk metin `#b3bdf0`; vurgu `#6fa4ff` → `#a794ff` gradyan.
- Trafik ışığı: yeşil `#6fe0c0`, sarı `#ffd66b`, kırmızı `#ff8fb1`.
- Açık tema: arka plan `#f4f8ff`; metin `#1b2f6b`; vurgu `#4c8dff`; yeşil `#1f9d78`, sarı
  `#c58a00`, kırmızı `#d1456b`.
- Köşeler: kart 22 px, buton tam yuvarlak; dokunma hedefi en az 44 px.

**Ekranlar:** Saklama bildirimi → Giriş/Kayıt/Şifremi unuttum (`/?reset=` bağlantısı)/Google
→ Açık rıza → 1 CV yükle (veya "CV'm yok" sihirbazı: iletişim, eğitim, deneyim, projeler,
yetenekler ve diller, özet, kontrol) → 2 CV'yi kontrol et ve düzenle → 3 İlan eşleşmesi (skor halkası,
trafik ışığı, mesaj, eksikler tablosu, ilanın okunmuş hâli, "bu becerilere sahip misin",
optimize butonu; altında "CV'ne uygun ilanlar" ve "iş uyarısı") → 4 Sonuç (önce/sonra skoru,
uyarlanmış CV, ön yazı ve kopyala butonu, PDF indir). Her ekranda: Gizlilik ve Veri kartı. Üst
çubukta: dil, tema, Planlar, Biz kimiz, Profilim, Çıkış. Profilim: hesap, plan, bu ayki kullanım,
şifre değiştirme, saklananlar, gizlilik ve silme. İlanın okunmuş hâlinde "Seçenekli yetenekler"
(`skill_alternatives`) ve "Bölüm" (`field_of_study`) gösterilir; "sahibim" kutusu yalnızca
`type: "skill"` olan eksikler içindir.

**Çalışma şeklimiz:**
1. Önce klasör yapısını, API istemcisini (tipli `fetch` sarmalayıcısı: token, zaman aşımı,
   hata kodu eşlemesi) ve i18n iskeletini kur. Bana göster.
2. Sonra ekranları sırayla yaz. Her ekranda hangi uç noktayı çağırdığını, hangi hata kodlarını
   nasıl gösterdiğini ve kuralların nasıl uygulandığını kısaca yaz.
3. Her adımın sonunda README bölüm 5'teki kontrol listesinden ilgili maddeleri işaretle.
4. Backend'in yapmadığı bir şeye ihtiyaç duyarsan uydurma: "backend'den şu gerekli" diye ayrı
   bir not olarak yaz.

Demo sunucusu `http://localhost:8000` adresinde çalışıyor (kullanıcı `demo`,
şifre `Hirelign-Sunum-2026`). Sunucu `http://localhost:5173` adresine CORS izni veriyor. Başla:
1. adımı yap.

---

## Bilinen tuzaklar (GPT bunları sık karıştırır)

- `POST /api/v1/auth/login` JSON değil **form** gövdesi bekler
  (`application/x-www-form-urlencoded`: `username`, `password`).
- `POST /api/v1/cv/parse` **multipart** gövde bekler (`file` alanı). `Content-Type` başlığını
  elle yazma, tarayıcı sınır (boundary) değerini kendisi ekler.
- `POST /api/v1/cv/render` cevabı JSON değil PDF'tir: `response.blob()` ile okunur.
- `optimize` isteğindeki `job` alanına analiz cevabındaki `job` nesnesi **olduğu gibi** konur;
  ilan metni tekrar gönderilmez.
- Skor eşikleri arayüzde yeniden hesaplanmaz; her zaman sunucunun `decision` nesnesi kullanılır.
- `mailed: true` olan uyarı eşleşmeleri arayüzde listelenmez.
- Bu sürümde yönetim (admin) ekranı yoktur. `GET /api/v1/auth/me` cevabındaki `role` alanını arayüzde
  kullanmayın.
- İlan uyarısında kullanıcı arama saatlerini kendisi seçer (`hours`, 0-23, **Türkiye saati**). Ücretsiz
  planda en çok 3 saat; sınır `AlertView.hours_limit` ile gelir, uyarı yokken plana göre tahmin edin.
  Sunucu fazlasını `422 alert_hours_limit` ile reddeder.
- Anlık ilan arama (arayüzde "Şimdi ilan bul") **ayrı bir hizmettir**: uyarıya ve saklı CV'ye bağlı değildir,
  ekrandaki CV ile `POST /api/v1/jobs/search` çağırır ve sonuçları aynı kartta gösterir. Uyarı kartına
  anlık arama düğmesi koymayın. (`POST /api/v1/vault/alert/run` hâlâ vardır ama arayüz kullanmaz.)
- Mülakat cevapları yalnızca bellekte tutulur: `localStorage`, `sessionStorage` veya IndexedDB'ye
  yazılmaz. Soru havuzu CV'den bağımsızdır; yalnızca analizden kategoriye bir kısayol vardır ve eşleştirme
  istemcide `aliases` ile yapılır (sunucuya bir şey gönderilmez).
- Soru havuzu gerçek şirket sorularını içermez; `notice` metnini sayfada gösterin ve hiçbir şirketin bu
  soruyu sorduğunu söylemeyin. `source: "ai"` soruları "Yapay zekâ yazdı" etiketiyle gösterin.
- `sponsor` kartı varsa her zaman "Sponsorlu" etiketiyle, yalnızca `https` bağlantıyla ve
  `rel="sponsored noopener noreferrer nofollow"` ile gösterin; bağlantıya kullanıcıya ait hiçbir değer
  eklemeyin ve kartı kullanıcıya göre değil kategoriye göre çıkarın.
- İşler sayfasında bir ilan işaretlenirken yalnızca kart gönderilir (`url, title, company, place,
  score, color_code, status`); `snippet` gönderilirse `422` döner. Gizlenen ilan aramada bir daha
  gelmez.
