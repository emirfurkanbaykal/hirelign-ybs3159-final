// F4-AC-11 (K-F4-1 = B, E109) ve F4-AC-12 (K-F4-2 = C, E110): kullanıcının seçtiği metinler birebir.
import { describe, expect, it } from 'vitest';
import { LINKEDIN_UYARISI, SITE_METNI } from '../../../src/lib/siteler/metin';

describe('kullanıcı kararı metinleri', () => {
  it('AC-11: LinkedIn uyarısı kısa metin (B)', () => {
    expect(LINKEDIN_UYARISI).toBe(
      "LinkedIn, tarayıcı eklentilerinin sitede çalışmasına izin vermiyor. LinkedIn'i eklersen hesabın kısıtlanabilir.",
    );
    expect(SITE_METNI.linkedinOnayKutusu).toBe('Riski anladım');
  });

  it('AC-12: ayarlar açıklaması kısa işleyiş cümlesi (C), vaat yok', () => {
    expect(SITE_METNI.aciklama).toBe(
      'Seçtiğin sitelerde ilan sayfasının köşesinde "Uyumu gör" düğmesi çıkar.',
    );
    expect(SITE_METNI.aciklama).not.toMatch(/kaydetmez|göndermez/);
  });
});
