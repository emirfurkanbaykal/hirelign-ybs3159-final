# Hirelign CRM • Mimari

```mermaid
flowchart TD
    A[Test formları veya web arayüzü] --> B[FastAPI form uçları]
    B --> C[(Ortak test veritabanı)]
    B --> D[İsteğe bağlı SMTP]
    E[CRM tarayıcı uygulaması] --> F[Oturum ve rol kontrolü]
    F --> G[CRM okuma ve yazma]
    G --> C
    H[Motor sunucusu] -->|X-Engine-Key| I[Motor anahtarı ve olay doğrulama]
    I --> C
    J[Sabit tohumlu veri] --> C
```

FastAPI, motorla aynı Python ekosistemini ve OpenAPI çıktısını sağlar. SQLAlchemy, SQLite ile yerel deneme ve PostgreSQL uyarlamasına olanak verir. Arayüz derleme gerektirmeyen HTML, CSS ve JavaScript ile hazırlanmıştır. Kişisel veriler yerine kurgu kayıtlar kullanılmalıdır.

Ekip hesabı tablosu adaylardan ayrıdır. Parolalar scrypt ile türetilir. Oturum belirteci tarayıcı belleğinde, özeti sunucuda tutulur ve sekiz saat sonra geçersiz olur. Pazarlama rolü aday adları yerine kod alır, destek ve kişisel kariyer beyanlarını alamaz. Demo için oluşturulan local_data/demo.txt yalnızca yerel bilgisayarda saklanmalıdır.

Her adayın farklı sayıda başvurusu, notu, beyanı, izni ve kullanım olayı olabilir. İletişim mesajı ve destek kaydı aynı işlemde oluşturulur. İnceleme talepleri ayrı durum akışına sahiptir. İşlemler sürüm numarasıyla korunur. Analiz ile beceri ve kampanya ile aday arasındaki çoktan çoğa ilişkiler ara tablolarla tutulur.

Ekip paneli veriyi girişte ve kaydetmede çeker; açık ekran yaklaşık 1,5 saniyede bir sürüm numarasını sorar ve değişiklik varsa kendini yeniler. Test ölçeğinde bütünlük için raporlar tarayıcıda hesaplanır. Daha büyük ölçekte sorgular, sayfalama ve toplulaştırma sunucuya taşınmalıdır. v6, asenkron SQLAlchemy ve asyncpg / aiosqlite kullanır. Yerel veritabanı kurulurken SQLAlchemy run_sync köprüsü kullanılır. CRM ekip giriş yolu /api/v1/crm/auth/login oldu. PostgreSQL’de public.users.id ile hirelign_crm.hl_candidates.external_id arasında bire çok olmayan, isteğe bağlı tekil UUID ilişkisi vardır. ER görseli CRM içi ilişkileri gösterir. Motor bağlantısı ve sürüm şartları için Hirelign-API-v6.md belgesine bakın. Motorun bu uçları çağıran kodu uygulama/app/services/crm klasöründedir.
