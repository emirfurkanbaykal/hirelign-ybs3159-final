import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { KosulKutusu } from '../../../components/KosulKutusu';
import { SiteSecimi } from '../../../components/SiteSecimi';
import { ODAK_CSS } from '../../../src/lib/otomatik/dugme';
import { KOSUL_METNI } from '../../../src/lib/ui/copy';
import { sahteChromeKur } from '../siteler/sahte-chrome';

// G6 düzeltme turu 1: odak halkası kontrastı, LinkedIn uyarısı odak/duyuru, boş listede "ve N daha".

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function parlaklik(hex: string): number {
  const k = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * k[0]! + 0.7152 * k[1]! + 0.0722 * k[2]!;
}
function oran(a: string, b: string): number {
  const [x, y] = [parlaklik(a), parlaklik(b)].sort((p, q) => q - p);
  return (x! + 0.05) / (y! + 0.05);
}

describe('odak halkası çift halka (G6-1)', () => {
  it('dış halka açık zemine ≥ 3:1, iç halka düğme mavisine ≥ 3:1', () => {
    const dis = /outline:\s*\d+px solid (#[0-9a-f]{6})/i.exec(ODAK_CSS)?.[1];
    const ic = /box-shadow:\s*0 0 0 \d+px (#[0-9a-f]{6})/i.exec(ODAK_CSS)?.[1];
    expect(dis).toBeTruthy();
    expect(ic).toBeTruthy();
    expect(oran(dis!, '#ffffff')).toBeGreaterThanOrEqual(3);
    expect(oran(ic!, '#1f4fd8')).toBeGreaterThanOrEqual(3);
    expect(ODAK_CSS).toContain(':focus-visible');
  });
});

describe('LinkedIn uyarısı odak ve duyuru (G6-2)', () => {
  it('açılınca bölüm role=region/aria-live ve odak onay kutusunda', async () => {
    sahteChromeKur();
    render(<SiteSecimi />);
    fireEvent.click(screen.getByRole('button', { name: /LinkedIn: Ekle/ }));
    const kutu = await screen.findByRole('checkbox');
    await waitFor(() => expect(document.activeElement).toBe(kutu));
    const bolum = kutu.closest('section[aria-live], section[role]');
    expect(bolum).not.toBeNull();
    expect(bolum!.getAttribute('aria-live') ?? bolum!.getAttribute('role')).toBeTruthy();
  });
});

describe('boş listede fazla sayısı (G6-3)', () => {
  it('koşul listesi boş, sayı 3 → "ve 3 koşul daha"', () => {
    render(<KosulKutusu kosullar={[]} sayilmayanlar={[]} kosullarFazlasi={3} />);
    expect(screen.getByText(KOSUL_METNI.fazlaKosul(3))).toBeTruthy();
  });
  it('ifade listesi boş, sayı 2 → "ve 2 ifade daha"', () => {
    render(<KosulKutusu kosullar={[]} sayilmayanlar={[]} sayilmayanlarFazlasi={2} />);
    expect(screen.getByText(new RegExp(KOSUL_METNI.fazlaSayilmayan(2)))).toBeTruthy();
  });
  it('ikisi de 0 ve boş → hiçbir şey çizmez', () => {
    const { container } = render(<KosulKutusu kosullar={[]} sayilmayanlar={[]} />);
    expect(container.innerHTML).toBe('');
  });
});
