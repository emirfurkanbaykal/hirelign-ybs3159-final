# Hirelign CRM özeti

Yerel sürüm · http://127.0.0.1:8020/crm/

## CRM ne işe yarıyor?

Hirelign, adayın CV'sini bir iş ilanıyla karşılaştırıp uyumunu gösteren bir web sitesi ve Chrome eklentisi. CRM ise ekibin ekranı: adayların siteyi ve eklentiyi nasıl kullandığını, iş arayışında nerede olduklarını ve hangi konuda yardım istediklerini tek yerde toplar. Ekip buradan destek taleplerini yanıtlar, CV inceleme isteklerini takip eder ve doğru kişilere uygun kampanyayı hazırlar.

## Bilgi nereden geliyor?

1. **Web paneli ve eklenti (motor):** Aday CV yüklediğinde, ilan analiz ettiğinde, CV ürettiğinde ya da iş arama durumunu değiştirdiğinde kısa bir özet CRM'e gider: ad soyad, skor, ilan başlığı, beceriler, süre. CV'nin kendisi, hesabın e-posta adresi ve ilan metni gitmez.
2. **Formlar:** "Bize ulaşın" mesajları Gelen kutusuna düşer ve e-posta olarak da iletilir. CV inceleme istekleri CV talepleri sayfasına düşer. Formu dolduranın yazdığı ad ve e-posta CRM'de saklanır.
3. **Ekip:** Not, talep, aday ve kampanya taslağını elle ekleyebilir.

Açık ekran yaklaşık 1,5 saniyede bir kendini yeniler; F5 gerekmez.

## Sayfalar

| Sayfa | Hangi soruyu yanıtlar? |
|---|---|
| Genel bakış | Bu dönem işler nasıl gidiyor? |
| Adaylar | Kim, hangi aşamada, en son ne yaptı? |
| CV talepleri | Kim CV'sine geri bildirim bekliyor? |
| Gelen kutusu | Hangi sorunlar açık, hangisi gecikti? |
| Kampanyalar | Kime ne söyleyeceğiz, önceki kampanyalar ne getirdi? |
| Kariyer sonuçları | Adaylar iş buldu mu, hâlâ arıyor mu? |
| Yaşam döngüsü | Kayıttan sonra kaçı kullanmaya devam ediyor? |
| Kullanım yoğunluğu | Kim ne kadar sık ve en son ne zaman kullandı? |
| Beceri bulutu | İlanlar en çok neyi istiyor, CV'lerde ne eksik? |
| Analizler | Hangi analiz yapıldı, skoru ve kaynağı ne? |
| Yapay zekâ | Analizler ne kadar sürüyor, nerede hata veriyor? |
| Yöntem ve ayarlar | Sayılar nasıl hesaplanıyor? |

Sağ alttaki CRM Asistanı, seçili döneme ait soruları önceden yazılmış kurallarla yanıtlar. Yapay zekâ kullanmaz, ücret oluşturmaz.

## Aday segmentleri ve kampanyaları

Segment, adayın başarılı analizlerine göre kendiliğinden belirlenir. Her segment için tasarlanan kampanya (yeni kurulumda taslaklar boş gelir, Kampanyalar sayfasından oluşturulur):

| Segment | Kim? | Kampanya | Amaç |
|---|---|---|---|
| Yeni | Henüz analiz denememiş | İlk analizini birlikte yapalım | İlk adımı attırmak |
| Takılan | Denemiş, sonuç alamamış | Analizin yarım kalmasın | Engeli kaldırmak |
| Keşfeden | Son 30 günde tek analiz | İkinci ilanla karşılaştır | Alışkanlık kazandırmak |
| Aktif | Son 30 günde en az iki analiz | Başvurudan mülakata hazırlan | CV üretimi ve mülakat provasına yönlendirmek |
| Pasifleşen | Son analizi 30–90 gün önce | İş arayışın nasıl gidiyor? | Durumunu öğrenmek, geri çağırmak |
| Geri dönen | En az 30 gün aradan sonra dönmüş | Yeniden hoş geldin, CV'n güncel mi? | Güncel CV ile devam ettirmek |

Alıcı sayısı kaydetme anına aittir. Listeye yalnız iletişim izni verenler girer; "İş buldum" ya da "Ara verdim" diyenler çıkarılır. **CRM kampanya göndermez**, bunlar taslaktır.

## Örnek veri

İlk kurulumda 800 sentetik aday gelir. Panelden, eklentiden ve formlardan gelen kayıtlar bunlara eklenir. **Ekrandaki sayılar örnek veriden gelir**; gerçek kullanıcı başarısı ya da pazar verisi değildir. Örnek kayıtlar "Sentetik" etiketi taşır ve "Kayıt türü" filtresiyle ayrılır.

## Kim neyi görür?

| Rol | Erişim |
|---|---|
| Yönetici | Bütün sayfalar |
| Destek uzmanı | Genel bakış, adaylar, analizler, CV talepleri, gelen kutusu, yöntem. Kariyer beyanlarını görmez. |
| Pazarlama uzmanı | Genel bakış, yaşam döngüsü, kullanım yoğunluğu, beceri bulutu, kampanyalar, yöntem. Ad yerine kod görür. |

## Bilinen sınırlar

- CRM yalnız bu bilgisayarda çalışır, internete açık değildir.
- Aday rızasını geri alınca CRM'deki adı kendiliğinden silinmez; hesabını silince silinir.
- "İş buldum" beyanı adayın kendi sözüdür. Hirelign sayesinde iş bulduğunu göstermez.
- Kampanya sonuçları simülasyondur; maliyet ve gelir tutulmadığı için getiri hesaplanmaz.

## Çalıştırma

Ana klasördeki `BASLAT.cmd` açar, `DURDUR.cmd` kapatır. Giriş bilgileri `crm/local_data/demo.txt` içindedir.
