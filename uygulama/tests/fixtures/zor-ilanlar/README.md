# Zor ilan seti (S1, GELISTIRME-SURECI §10.2)

Gerçek ilanlarda görülen dağınık kalıplardan türetilmiş **kurgusal** ilanlar. Hiçbiri gerçek bir ilanın kopyası değildir: şirketler "Örnek … A.Ş.", aday persona Can Yalın. Gerçek kişi, gerçek şirket, gerçek ilan metni bu klasöre girmez.

Her ilan iki dosyadır:

- `NN-ad.txt`: ilan metni (eklentinin motora gönderdiği düz metin gibi).
- `NN-ad.json`: beklenen sonuç.

| Alan | Anlamı |
|---|---|
| `kimlik`, `kalip`, `et` | Dosya adı, hangi gerçek dünya kalıbını taklit ettiği, hangi elle test bulgusundan (ET-n) geldiği |
| `metin` | İlan metni dosyası |
| `sahte_model_cevabi` | Sahte modelin (`tests/fakes.py` `FakeLLMProvider`) döndüreceği kayıtlı cevap. **Bilerek hatalıdır**: gerçek modelin elle testte yaptığı türden okuma hatalarını içerir (tanıtımdaki alan adını bölüm sanmak gibi). Kurallar bu hataları temizlemelidir |
| `beklenen` | Kurallardan sonra kalması gereken okuma (`languages` yalnız dil adları, `field_of_study` bölüm adları ya da `null`) |
| `olmamasi_gerekenler` | Okumanın hiçbir listesinde (beceri, dil, diğer koşullar, bölüm) görünmemesi gerekenler |
| `kosul_sayilmayanlar` | Metinde geçtiği hâlde koşul sayılmayıp düşürülen ve adaya "koşul sayılmayanlar" satırında gösterilen öğeler (`not_counted`, F3-AC-56, F3-AC-58) |
| `skorlanabilir_kosul_sayisi` | Panelin "karşılaştırılabilen koşul" sayısı (F3-AC-63): gereksinim satırları + istenen deneyim yılı |
| `gercek_model_beklentisi` | Sahte modelle sınanamayan, **kullanıcının gerçek modelle elle deneyeceği** beklentiler (G12, E75). Faz sonunda `ELLE-TEST.md`'ye aktarılır |

Testler: `tests/test_zor_ilanlar.py` (sahte model, ağ yok, anahtar yok). Gerçek modelle hiçbir test yazılmaz ve çalıştırılmaz (E75).

Kural: her yeni elle test bulgusu ve her yeni okuma hatası bu sete en az bir ilan ekler (S1). Yeni ilan eklerken sahte cevap, bulgudaki hatayı yeniden üretmeli; beklenen ve olmaması gerekenler listesi yazılmadan ilan eklenmez.

| # | Kalıp | Bulgu |
|---|---|---|
| 01 | Tanıtımda faaliyet alanları (psikoloji, mimarlık, yazılım); tek gerçek koşul öğrenci/mezun | ET-1, ET-2 |
| 02 | Koşullar ayrı "Aday Kriterleri" kutusunda; tanıtımda sektörler | ET-1 |
| 03 | Yalnız öğrencilik/mezuniyet koşulu; tanıtımda "15 yıldır" | ET-1, ET-2, S6 |
| 04 | İngilizce ilan; "About us"ta sektörler ve ekip dilleri | ET-1 |
| 05 | Başlıksız tek paragraf: tanıtım, görev, koşul karışık | ET-1 |
| 06 | "Yazılım veya ilgili bölüm"; aday YBS mezunu | ET-1, ET-3 |
| 07 | Numaralı başlıklar ("1. Hakkımızda", "4) Yan Haklar"); görevde araç ve kişisel beceri, tanıtımda ve yan haklarda sektör | ET-1 (F4, E101) |
