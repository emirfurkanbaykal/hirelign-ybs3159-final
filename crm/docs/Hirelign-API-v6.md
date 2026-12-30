# Hirelign • Motor ve CRM v6 bağlantı notu

18 Aralık 2026 • Yusuf için çalışma sözleşmesi

Bu sürüm, paylaşılan teknik notlara ve kaynak ZIP’in 008 sürümüne göre hazırlanmıştır. Planın 6.3 metni pakette bulunmadığından alan adları, skor ölçeği, izin alanı ve silme kapsamı ekip için öneridir. Mevcut motor kodu değiştirilmedi.

## Kimlik ve veritabanı

- Motorun kullanıcı tablosu, UUID anahtarı ve POST /api/v1/auth/login yolu korunur. CRM ekip giriş ve çıkışı POST /api/v1/crm/auth/login ve POST /api/v1/crm/auth/logout yollarındadır. Giriş gövdesi email ve password alanlarını taşır. Ekip oturumu ayrı kalır.
- Yerel geliştirme sqlite+aiosqlite, ortak test postgresql+asyncpg kullanır. PostgreSQL’de iki servis aynı veritabanında ayrı şemalara bağlanır. Motorun tablosu public.users, CRM bağlantısı hirelign_crm.hl_candidates.external_id → public.users.id şeklindedir. Bu alan UUID ve benzersizdir. Hesapsız test formları ve sentetik adaylar için boştur.
- CRM’in kendi candidate_id değeri UUID değildir. candidate ve activity yanıtlarındaki anahtarları karıştırmayın. Silme ve pazarlama izni güncelleme yollarında motor UUID’sini kullanın.
- ENGINE_KEY iki servisin ortamında aynı, en az 24 karakterli gizli bir değer olmalıdır. X-Engine-Key başlığı yalnızca sunucular arası kullanılır. Bu anahtar eklentiye, tarayıcıya veya GitHub’a konmaz. Motor hesabı kendi doğrulanmış oturumundan belirler. Aşağıdaki tüm yollar /api/v1/engine altındadır.

| Metot ve yol | Gövde veya görev |
|---|---|
| POST /candidate | external_id, name, isteğe bağlı job ve allow. Takma ad kullanın. Aynı UUID ile tekrar çağrı mevcut candidate_id değerini verir. İlk izin varsayılan olarak kapalıdır. |
| POST /activity | event_id, candidate_id, kind, success zorunludur. Örnek aşağıda. |
| POST /career | candidate_id ve state ile yeni beyan yazar. |
| PUT /candidates/{external_id}/consent | {"allow":false} veya {"allow":true}. Yalnızca kampanya izni. |
| DELETE /candidates/{external_id} | Gövde yok. CRM bağlantısını ve bağlı verileri siler. Motor hesabını silmez. |

## Motor tarafında örnek

Yerel test verisiyle, PostgreSQL kullanılıyorsa var olan bir deneme kullanıcısının UUID’siyle uygulayın. Bu örnek doğrudan motor tarafındaki asenkron kod için hazırlanmıştır.

```python
import os, httpx

async def report(user_id, stable_event_id):
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8020/api/v1/engine/",
        headers={"X-Engine-Key": os.environ["ENGINE_KEY"]},
        timeout=8,
    ) as api:
        r = await api.post("candidate", json={
            "external_id": str(user_id), "name": "Test adayı", "job": "İş analisti"
        })
        cid = r.raise_for_status().json()["candidate_id"]
        result = await api.post("activity", json={
            "event_id": str(stable_event_id), "candidate_id": cid,
            "kind": "analysis", "success": True, "trigger": "manual",
            "score": 82.5, "target_position": "İş analisti", "source": "extension",
            "required": ["BPMN", "SQL"], "missing": ["SQL"],
            "ms": 910, "tokens": 1430
        })
        return result.raise_for_status().json()
```

- score 0–100 arasında sayısal veya null. Sadece başarılı analysis olaylarında puan ve beceri kabul edilir. Skor verilmezse ortalamaya girmez. Önceki veriler için puan uydurulmadı.
- target_position ilan özelindeki pozisyondur. Profildeki job alanından bağımsızdır. source için kısa bir kaynak adı gönderin, tam URL göndermeyin. Eklentiyle otomatik taramada trigger alanını mutlaka automatic gönderin. Aksi hâlde eski istemciler için manual varsayılır. Otomatik olaylar KPI, R/F, yaşam döngüsü, kampanya ve beceri sıklığı dışında tutulur.
- kind değerleri analysis, cv, opt, interview, feedback. required en fazla 80 terimdir. missing bunun alt kümesidir. Ekran görüntüsü, ilan metni, CV ve modelin serbest yanıtı gönderilmez.
- event_id en fazla 80 karakter ve sistem çapında tekil olmalıdır. Aynı olay tekrarlanırsa created=false, değişen gövdeyle aynı kimlik gelirse 409 döner. Olay zamanı sunucunun kabul zamanıdır. Gecikmiş olay kuyruğu henüz yoktur.
- Kariyer beyanı için İş arıyorum, Başvurdum, Mülakattayım, İş buldum ve Ara verdim kabul edilir. Son iki seçenek yeni beyana kadar iş arama kampanyalarını durdurur. Motorun ekleyeceği profil alanları kendiliğinden kopyalanmaz. Değişiklikleri motorun bu uçlara iletmesi gerekir.
- İzin geri çekildiğinde kayıtlı taslak alıcılarından aday çıkarılır. Geçmiş erişim olayları saklanır. Mesaj gönderimi yoktur. KVKK metninin kabulü pazarlama izni yerine kullanılamaz.
- Silme, kişiye bağlı analizleri, analiz–beceri ilişkilerini, beyanları, talepleri, notları, izinleri ve alıcı ilişkilerini kaldırır. Ortak terim sözlüğünü ve kampanya tanımını korur. İlk çağrı deleted=true, tekrar çağrı deleted=false döndürür. Hesap silme yetkisi motordadır. PostgreSQL’de kullanıcı silinmesi de bağlantıyı ON DELETE CASCADE ile kaldırır. Başka hesapları etkilememek için hizmet anahtarı çağrılarını motor içinde yetkilendirin.
- Hatalar 403 hizmet anahtarı, 404 bağlı aday yok, 409 kimlik veya sürüm çakışması, 422 geçersiz alan. Tam şema docs/openapi.json içindedir.

## Yusuf’un uygulayacağı birleştirme

1. Son motor dalında alembic heads ile güncel uç sürümü kontrol edin. Kaynak ZIP’te 008 bulundu. Başka sürüm eklendiyse doğrudan 008’den ikinci dal açmayın. Yeni uç üzerinde revizyonu yeniden değerlendirin.
2. İzole bir PostgreSQL test kopyasında integration/009_crm.py dosyasını motorun migrations/versions dizinine ekleyin. Önce motorun veri saklama kuralları açısından ayrı şemayı inceleyin. CRM tablosu tanımlarını motorun Base.metadata koleksiyonuna eklemeyin. Denetimler açık kalmalı. Motorun dört tabloluk denetimi CRM şemasını denetlemez. CRM’in erişim, saklama ve silme kuralları ayrıca incelenmelidir.
3. Motorun DATABASE_URL bağlantısıyla alembic upgrade head çalıştırın. Geçiş public.users.id UUID ve PostgreSQL varsayar. SQLite için bu revizyon çalışmaz. SQLite geliştirmesinde CRM kendi ayrı yerel dosyasını oluşturur.
4. CRM_DATABASE_URL aynı test veritabanına postgresql+asyncpg ile bağlanmalı. CRM kendi bağlantısında yalnızca hirelign_crm şemasını arar. İki servise ayrı veritabanı yetkileri tanımlayın. CRM_SEED=0 kullanın. Bu çalışma paketi yerel test içindir. Canlıya açmayın.
5. Giriş yollarını, aday kaydını, aynı olayın tekrarını, otomatik taramayı, izin iptalini ve yalnızca deneme hesabıyla silmeyi kontrol edin. Mevcut tüm CRM kayıtlarını kaldıracağı için downgrade yalnızca boş veya geri yüklenebilir test kopyasında denenmelidir.

## Web formları

POST /api/v1/reviews ve POST /api/v1/contact değişmedi. Örnek /test/ adresindedir. JSON alanları name, email, title, body, privacy=true, allow=false, website="" biçimindedir. Başarılı yanıt 201, receipt ve candidate_id içerir. Her form bağımsız test profili oluşturur. Üye hesabını e-posta benzerliğiyle birleştirmeyin.
