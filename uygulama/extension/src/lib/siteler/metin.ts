// F4-T1 metinleri tek yerde (E99). LINKEDIN_UYARISI: K-F4-1 = B (E109).
// SITE_METNI.aciklama: K-F4-2 = C (E110); gizlilik politikası bağlantısı F6'da eklenir.

export const SITE_METNI = {
  baslik: 'Okuma siteleri',
  aciklama:
    'Seçtiğin sitelerde ilan sayfasının köşesinde "Uyumu gör" düğmesi çıkar.',
  digerSiteler: 'Listede olmayan sitelerde ilanı açıp araç çubuğundaki Hirelign simgesine bas.',
  ekle: 'Ekle',
  kaldir: 'Kaldır',
  eklendi: 'Eklendi',
  reddedildi: "İzin verilmedi. Siteyi eklemek için Chrome'un açtığı pencerede izin ver.",
  kayitHatasi: 'Site eklenemedi. Tekrar dene.',
  linkedinBaslik: 'LinkedIn hakkında',
  linkedinOnayKutusu: 'Riski anladım',
  linkedinEkle: "LinkedIn'i ekle",
  vazgec: 'Vazgeç',
} as const;

export const LINKEDIN_UYARISI =
  "LinkedIn, tarayıcı eklentilerinin sitede çalışmasına izin vermiyor. LinkedIn'i eklersen hesabın kısıtlanabilir.";
