# Veritabanı ve sentetik veri

## Motor veritabanı

Şema `uygulama/migrations/versions/` içindeki Alembic göçleriyle (001–013) kurulur; `BASLAT.cmd` bunları kendiliğinden uygular. Tablolar `uygulama/app/db/models.py` dosyasında tanımlıdır.

| Tablo | İçerik |
|---|---|
| `users` | Hesap, rol, rıza, aylık kota, kariyer durumu |
| `api_keys` | Hesaba bağlı API anahtarlarının özetleri |
| `usage_logs` | İşlem türü, süre, token sayısı |
| `vault_items` | Şifrelenmiş CV ve kayıtlı ilanlar |
| `crm_outbox` | CRM'e gönderilecek olaylar |

## CRM veritabanı

- Şema: [crm/database/schema.sql](../crm/database/schema.sql)
- ER diyagramı:

![ER diyagramı](../crm/database/er-diagram.png)

## Sentetik veri

CRM ilk açıldığında 800 kurgu adayla dolar. Kişiler gerçek değildir, e-posta adresleri `example.com` altındadır ve her kayıt `is_synthetic` alanıyla işaretlidir.

| Dosya | Görevi |
|---|---|
| [crm/database/generator.cjs](../crm/database/generator.cjs) | Sabit tohumla temel veriyi üretir |
| [crm/database/seed.json](../crm/database/seed.json) | Üretilmiş temel veri |
| [crm/backend/ornek.py](../crm/backend/ornek.py) | Kayıtları bugünün tarihine taşır; beyan, skor, talep ve iletişim dağılımını gerçek kullanıma benzetir |

Yeniden üretmek için:

```powershell
node crm\database\generator.cjs
```

Örnek kayıtları bugüne göre baştan kurmak için, CRM kapalıyken:

```powershell
cd crm
.\.venv\Scripts\python.exe -m backend.ornek
```

Komut gerçek kayıtlara dokunmaz. Örnek bir kayda elle not eklenmişse durur ve bunu söyler.

Aday uygulamasının kurgu CV'si ve ilanları `uygulama/docs/frontend/demo/` içindedir.
