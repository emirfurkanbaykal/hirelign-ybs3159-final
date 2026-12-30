import { afterEach, describe, expect, it, vi } from 'vitest';
import { DUGME_KOK_KIMLIGI, ODAK_CSS, dugmeyiKur } from '../../../src/lib/otomatik/dugme';

// K3-06: sayfa CSS'i düğmenin kökünü gizleyemez, büyütemez, taşıyamaz. Kurgusal sayfa.
afterEach(() => {
  document.body.innerHTML = '';
  document.head.innerHTML = '';
});

describe('K3-06 kök stilleri satır içi !important', () => {
  const KORUNAN = [
    'position', 'right', 'bottom', 'top', 'left', 'z-index', 'display', 'visibility',
    'opacity', 'transform', 'width', 'height', 'margin', 'pointer-events',
  ];

  it('korunan özelliklerin hepsi important öncelikli', () => {
    dugmeyiKur(document, vi.fn());
    const kok = document.getElementById(DUGME_KOK_KIMLIGI)!;
    for (const ozellik of KORUNAN) {
      expect(kok.style.getPropertyValue(ozellik), ozellik).not.toBe('');
      expect(kok.style.getPropertyPriority(ozellik), ozellik).toBe('important');
    }
    expect(kok.style.getPropertyValue('position')).toBe('fixed');
    expect(kok.style.getPropertyValue('display')).toBe('block');
    expect(kok.style.getPropertyValue('visibility')).toBe('visible');
    expect(kok.style.getPropertyValue('opacity')).toBe('1');
    expect(kok.style.getPropertyValue('pointer-events')).toBe('auto');
  });

  it('sayfa stil sayfasının display:none !important kuralı satır içi important karşısında kazanamaz', () => {
    const stil = document.createElement('style');
    stil.textContent = `#${DUGME_KOK_KIMLIGI}{display:none !important;width:100vw !important}`;
    document.head.appendChild(stil);
    dugmeyiKur(document, vi.fn());
    const kok = document.getElementById(DUGME_KOK_KIMLIGI)!;
    // CSS basamağı: satır içi !important, yazar !important'ını yener; burada satır içi değerin korunduğunu denetleriz.
    expect(kok.style.getPropertyValue('display')).toBe('block');
    expect(kok.style.getPropertyPriority('display')).toBe('important');
    expect(kok.style.getPropertyValue('width')).not.toBe('100vw');
  });

  it('odak halkası kuralı bozulmadı', () => {
    expect(ODAK_CSS).toContain('button:focus-visible');
    expect(ODAK_CSS).toContain('outline:3px solid #111111');
  });
});
