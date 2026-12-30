import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import SidepanelApp from '../../entrypoints/sidepanel/App';
import { SKOR_NOTU } from '../../src/lib/uyari';

afterEach(() => {
  cleanup();
});

describe('SKOR_NOTU', () => {
  it('tam uyarı metnini doğrular', () => {
    expect(SKOR_NOTU).toBe('Uyum skoru işe alınma şansı değildir.');
  });

  it('yan panel boş durum ekranında sabit notu gösterir', () => {
    render(<SidepanelApp />);

    expect(screen.getByRole('heading', { name: 'Hirelign' }).textContent).toBe(
      'Hirelign',
    );
    expect(
      screen.getByText(
        'Bir iş ilanını açtıktan sonra burada uyumunu göreceksin.',
      ).textContent,
    ).toBe('Bir iş ilanını açtıktan sonra burada uyumunu göreceksin.');
    expect(screen.getByText(SKOR_NOTU).textContent).toBe(
      'Uyum skoru işe alınma şansı değildir.',
    );
  });
});
