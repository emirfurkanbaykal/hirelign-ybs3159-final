export const BEKLEME_MESAJI = (saniye: number): string =>
  `Çok sık denedin. ${saniye} saniye sonra tekrar dene.`;

export const HATA_MESAJI = {
  invalid_credentials: 'E-posta ya da şifre yanlış.',
  email_not_verified: 'Önce e-posta adresini doğrula.',
  too_many_attempts: 'Çok fazla deneme oldu. Birkaç dakika sonra tekrar dene.',
  consent_required: "Önce web'de onaylarını ver.",
  saved_cv_not_found: "Önce panelde CV'ni kaydet.",
  rate_limited: 'Çok sık denedin. Biraz bekleyip tekrar dene.',
  quota_exceeded: 'Bu ayki analiz hakkın doldu.',
  job_posting_not_a_job_posting:
    'Bu metinde karşılaştırılacak kriter bulamadım. İlan metnini seçip tekrar dene.',
  job_posting_no_requirements:
    'Bu metinde karşılaştırılacak kriter bulamadım. İlan metnini seçip tekrar dene.',
  scoring_no_requirements:
    "Bu ilanda CV'nle karşılaştırılabilen bir koşul bulamadım. İlandaki koşulları kendin kontrol et.",
  job_posting_extraction_failed:
    'Bu ilanın gereksinimleri okunamadı. Yalnız aranan nitelikler bölümünü seçip tekrar dene.',
  llm_unavailable: 'Analiz şu an yapılamıyor. Biraz sonra tekrar dene.',
  request_validation_error:
    'Okunan metin uygun uzunlukta değil. İlan metnini seçip tekrar dene.',
  payload_too_large:
    'Okunan metin uygun uzunlukta değil. İlan metnini seçip tekrar dene.',
  invalid_response: 'Sonuç okunamadı. Tekrar dene.',
  network_error: 'Hirelign sunucusuna ulaşılamadı.',
  unknown_error: 'Analiz şu an yapılamıyor. Biraz sonra tekrar dene.',
  session_expired: 'Oturumun sona erdi. Yeniden giriş yap.',
} as const;

export const KALITE_KAPISI_MESAJI = {
  too_short:
    'Bu sayfada ilan metni bulamadım. İlan metnini seçip tekrar dene.',
  too_long:
    'Okunan metin çok uzun. Yalnızca ilan metnini seçip tekrar dene.',
  no_requirements:
    'Okunan metinde aranan nitelikler bölümünü bulamadım. İlan metnini seçip tekrar dene.',
} as const;

export const DESTEKLENMEYEN_SAYFA_MESAJI =
  'Bu sayfada okuma yapılamıyor. Bir iş ilanı sayfası açıp tekrar dene.';

export const PANEL_METNI = {
  uygulamaAdi: 'Hirelign',
  bosAciklama: 'Bir iş ilanını açtıktan sonra burada uyumunu göreceksin.',
  okunuyor: 'İlan okunuyor…',
  analizEdiliyor: 'Uyum hesaplanıyor…',
  hataBasligi: 'Bir sorun oluştu',
  desteklenmeyenBasligi: 'Sayfa okunamıyor',
  okumaHatasi:
    'Sayfa metni okunamadı. İlanın metnini sayfada fareyle seçip simgeye tekrar bas.',
  webdeAc: "Web'de aç",
  siteleriSec: 'Okuma sitelerini seç',
} as const;

export const SKOR_METNI = {
  halkaEtiketOnEki: 'Uyum skoru',
  tanim:
    "Uyum skoru, ilandaki zorunlu ve tercih edilen kriterlerin CV'nde ne kadar kanıtlandığına göre hesaplanır. İşe alınma şansı değildir.",
} as const;

export const SONUC_METNI = {
  varsayilanIlanBasligi: 'İlan',
  skoruDusurenlerBasligi: 'Skoru düşürenler',
  skoruDusurenYok: 'Skoru düşüren kriter yok.',
  sifirKayipNotu:
    '−0, yalnız bu kriter karşılansa da skorun henüz değişmeyeceği anlamına gelir; çünkü aynı anda birden çok zorunlu kriter eksik.',
  kayipNotu:
    'Her kayıp tek başına hesaplanır: yalnızca o kriter karşılansaydı skorun ne kadar artacağını gösterir. Kayıpların toplamı aradaki farka eşit olmayabilir. Çok sayıda zorunlu kriter eksikse her birinin payı küçük görünür; bu, önemsiz oldukları anlamına gelmez.',
  karsiladiginKriterlerOnEki: 'Karşıladığın kriterler',
  kazanmaOnerisi:
    "Eksik bir kriteri CV'ne yazmayı değil, kazanmayı öneririz.",
  okunanMetniGor: 'Okunan metni gör',
  baslikOkunamadi: 'Başlık okunamadı',
  kararCumlesi: 'Başvurup başvurmamak senin kararın.',
  deneyimSuresiBasligi: 'Deneyim süresi',
  oneCikanNeden: (istenen: string, bulunan: string) =>
    `Öne çıkan neden: ilan ${istenen} yıl deneyim istiyor, CV'nde ${bulunan} var.`,
  deneyimBulunamadi: "CV'nde deneyim süresi bulunamadı.",
  deneyimIlanOnEki: 'İlan',
  deneyimIstiyorOrta: 'yıl deneyim istiyor,',
  deneyimCvOnEki: "CV'nde",
  deneyimBulunduSonEki: 'yıl bulundu.',
} as const;

export const KRITER_TURU = {
  mandatory: 'Zorunlu',
  preferred: 'Tercih',
} as const;

export const DURUM_ETIKETI = {
  matched: 'Kanıt var',
  near_miss_on_ek: 'Benzer beceri var · en yakın:',
  level_unknown: 'Dil var, seviye yazmıyor',
  missing: 'Kanıt yok',
  missing_yazili: "CV'nde geçiyor, beceri listende yok",
} as const;

export const OKUNAN_METIN_EKRANI = {
  baslik: 'Okunan metin',
  kaynakBasligi: 'Kaynak',
  metinEtiketi: 'Okunan ilan metni',
  duzeltmeBilgisi:
    'Metni düzelt: İlanın metnini sayfada fareyle seç, sonra simgeye tekrar bas.',
  geriDon: 'Sonuca dön',
  hatayaDon: 'Geri dön',
  kaynaklar: {
    selection: 'Seçtiğin metin',
    adapter: 'Site okuyucusu',
    readability: 'Genel okuyucu',
  },
} as const;

export const GIRIS_METNI = {
  baslik: 'Giriş yap',
  aciklama: 'Uyumunu hesaplamak için Hirelign hesabınla oturum aç.',
  kullaniciEtiketi: 'E-posta ya da kullanıcı adı',
  sifreEtiketi: 'Şifre',
  girisYap: 'Giriş yap',
  girisYapiliyor: 'Giriş yapılıyor…',
  webdeAc: "Hesabın yok mu? Web'de aç",
} as const;

export const KOSUL_METNI = {
  kutuBasligi: 'Skora girmeyen koşullar',
  kutuAciklamasi: 'Bunları kendin kontrol et; skor bu koşulları ölçmez.',
  azKosul: (n: number) =>
    `Bu ilanda karşılaştırılabilen koşul az (${n}). Skoru buna göre değerlendir.`,
  sayilmayanlarOnEki:
    'İlanda geçen ama koşul sayılmayanlar (şirket tanıtımı, görevler ya da yan haklar bölümlerinde):',
  fazlaKosul: (n: number) => `ve ${n} koşul daha`,
  fazlaSayilmayan: (n: number) => `ve ${n} ifade daha`,
} as const;

export const KAYIT_METNI = {
  kasaKapali: 'Kaydetme şu an yapılamıyor. Biraz sonra tekrar dene.',
  kaydedilemedi: 'İlan kaydedilemedi. Tekrar dene.',
  kaydet: 'İlanı kaydet',
  kaydediliyor: 'Kaydediliyor…',
  kaydedildi: 'Kaydedildi',
  listeBaglantisi: "Kayıtlı ilanlarını web'de gör",
  goruntuNotu: 'Skor, kaydettiğin anki analizle saklanır. İlanın gereksinimleri saklanır, tam metni saklanmaz.',
  baglantiYok: 'Bu sayfa kaydedilemiyor: bağlantısı güvenli değil.',
} as const;
