import { describe, expect, it } from 'vitest';
import { kayitBaglantisi } from '../../../src/lib/kayit/baglanti';

// F3 (kırmızı iskelet): F3-AC-27. Bağlantı yalnız "İlanı kaydet" ile motora gider (F3-SPEC §4.1).
describe('kayitBaglantisi', () => {
  it('https bağlantının parçasını atar, yolu ve sorguyu korur', () => {
    expect(
      kayitBaglantisi('https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-1?jk=1#bolum'),
    ).toBe('https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-1?jk=1');
    expect(kayitBaglantisi('https://tr.indeed.com/viewjob?jk=abc123')).toBe(
      'https://tr.indeed.com/viewjob?jk=abc123',
    );
  });

  it('https olmayan, ayrıştırılamayan ya da çok uzun bağlantıda null döner', () => {
    expect(kayitBaglantisi('http://www.kariyer.net/is-ilani/1')).toBeNull();
    expect(kayitBaglantisi('chrome://extensions')).toBeNull();
    expect(kayitBaglantisi('file:///c:/ilan.html')).toBeNull();
    expect(kayitBaglantisi(undefined)).toBeNull();
    expect(kayitBaglantisi('bu bir bağlantı değil')).toBeNull();
    const uzun = `https://www.ornek-veri.com.tr/ilan/${'a'.repeat(2001)}`;
    expect(kayitBaglantisi(uzun)).toBeNull();
  });
});
