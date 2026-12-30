# Mimari ve veri akışı

Hirelign iki bağımsız servisten oluşur. İkisi de FastAPI ile yazılmıştır, ayrı veritabanı kullanır ve yalnızca `localhost` üzerinde çalışır.

| Servis | Adres | İçerik |
|---|---|---|
| Web sitesi ve motor | `http://localhost:8000` | `/` tanıtım sitesi, `/panel/` web paneli, `/api/v1` API (Chrome eklentisi de bunu kullanır) |
| CRM | `http://127.0.0.1:8020/crm/` | Ekip ekranı, formlar, motordan gelen olaylar |

## Veri akışı

```mermaid
flowchart LR
    ADAY([Aday]) --> SITE[Web sitesi ve panel]
    ADAY --> EKL[Chrome eklentisi]
    SITE -->|/api/v1| API[Motor: FastAPI]
    EKL -->|/api/v1| API
    API --> KAPI{Giriş, rıza ve kota}
    KAPI --> CV[CV ve ilan okuma]
    CV <--> OAI[(OpenAI API)]
    CV --> SKOR[Skor: sabit formül]
    SKOR --> URET[İlana özel CV ve ön yazı]
    URET <--> OAI
    URET --> DENET[Uydurma denetimi]
    DENET --> PDF[PDF]
    API --> MDB[(Motor veritabanı: şifreli kasa)]
    API --> KUYRUK[(crm_outbox kuyruğu)]
    KUYRUK -->|X-Engine-Key| CRM[CRM sunucusu]
    SITE -->|iletişim formu, motor üzerinden| CRM
    SENT[seed.json ve ornek.py: sentetik veri] --> CDB[(CRM veritabanı)]
    CRM --> CDB
    EKIP([Ekip]) --> EKRAN[CRM ekranı]
    EKRAN <--> CRM
```

## Yapay zekâ nerede kullanılır, nerede kullanılmaz?

| İş | Yöntem |
|---|---|
| CV ve ilan metnini alanlara ayırma | Dil modeli, sabit şemaya zorlanmış çıktı |
| Beceri eşleştirme | Sözlük, sonra embedding benzerliği; belirsiz kalanlarda model hakemliği |
| Uyum skoru | Kod içindeki sabit formül. Skoru model vermez. |
| İlana özel CV ve ön yazı | Dil modeli, ardından CV'de olmayan bilgiyi reddeden denetim |
| İlan arama | OpenAI web araması, ardından yer, tarih ve bağlantı kontrolü |
| Mülakat | Hazır soru havuzu; ek soru ve geri bildirim dil modelinden |
| CRM asistanı | Yazılı kurallar, model kullanmaz |

Modele verilen sistem istemleri [istem kitapçığında](istem-kitapcigi.md) yer alır.

## CRM bağlantısı

Motor, bir analizi ya da durum değişikliğini kendi işlemiyle birlikte `crm_outbox` tablosuna yazar, arka planda CRM'e gönderir. CRM kapalıysa kayıt kuyrukta kalır ve sonra gönderilir. Aynı olay iki kez gelirse CRM bir kez işler. Açık CRM ekranı kısa aralıklarla sürüm numarasını sorar ve değişiklik varsa kendini yeniler.

CRM'e giden: ad soyad, skor, ilan başlığı, beceriler, süre, durum. Gitmeyen: CV'nin kendisi, hesap e-postası, ilan metni.

Ayrıntılar: [motor mimarisi ve darboğazlar](../uygulama/docs/mimari-ve-darbogazlar.md), [CRM mimarisi](../crm/docs/mimari.md), [CRM API belgesi](../crm/docs/Hirelign-API-v6.md).
