# Test raporu

30 Aralık 2026 · Windows 11, Python 3.12, Node 26 · Teslim klasörünün temiz bir kopyası

| Test | Sonuç |
|---|---|
| `KURULUM.cmd` ile sıfırdan kurulum | Başarılı |
| Motor (pytest) | 9.821 geçti, 96 atlandı, 0 kaldı |
| Aday paneli (Node test runner) | 115 geçti, 0 kaldı |
| Chrome eklentisi (Vitest) | 442 geçti, 0 kaldı; TypeScript denetimi temiz |
| CRM (`tests.check`) | Bütün kontroller geçti |

Atlanan 96 testin çoğu PostgreSQL sunucusu ister (`TEST_POSTGRES_URL`); biri ücretli canlı OpenAI testidir. Motor testleri, geliştirme paketleri önceden kurulu bir sanal ortamla çalıştırıldı.

## Tarayıcıda uçtan uca demo

`DEMO.cmd` ile açılan sistemde, kurgu aday ve ilanla:

1. Site ve panel açıldı, demo hesabıyla giriş yapıldı, rıza verildi.
2. Örnek CV yüklendi, okunan alanlar kontrol edilip kaydedildi.
3. İlan metni yapıştırıldı; uyum skoru %60 ve skoru düşüren üç neden göründü.
4. Analiz, açık CRM ekranına sayfa yenilenmeden 2,8 saniyede düştü.
5. İlan kaydedildi, ilana özel CV üretildi ve PDF indirildi.
6. Panel sayfaları telefon genişliğinde açıldı.

## Gerçek modda denenen ve denenmeyen

`BASLAT.cmd` bu kopyada açıldı, `create_user` ile hesap oluşturulup giriş yapıldı. Bu kopyada OpenAI'a ücretli istek gönderilmedi. Gerçek OpenAI bağlantısı geliştirme klasöründe ve ders sunumunda kullanıldı.

## Testleri yeniden çalıştırma

```powershell
cd uygulama
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q -n 4
node --test "web/tests/*.test.mjs"
cd extension
npm ci
npm run build
npm test
cd ..\..\crm
.\.venv\Scripts\python.exe -X utf8 -m tests.check
```

Motor testleri yaklaşık 10 dakika sürer. Eklenti testlerinden sekizi derlenmiş çıktıyı denetler, bu yüzden önce `npm run build` gerekir. PDF testleri için Pango'nun kurulu olması ve `WEASYPRINT_DLL_DIRECTORIES` değişkeninin Pango klasörünü göstermesi gerekir.
