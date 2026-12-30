import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ErrorView } from '../../../components/ErrorView';
import { HataSiniri } from '../../../components/HataSiniri';
import { LoginForm } from '../../../components/LoginForm';
import { LossTable } from '../../../components/LossTable';
import { MatchedList } from '../../../components/MatchedList';
import { ReadTextView } from '../../../components/ReadTextView';
import { ScoreRing } from '../../../components/ScoreRing';
import type { MineExperience, MineRequirement } from '../../../src/lib/api/schema';
import { HATA_MESAJI } from '../../../src/lib/ui/copy';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe('ScoreRing', () => {
  it('band rengini, aria-label metnini ve tam tanım cümlesini gösterir', () => {
    const { container, rerender } = render(<ScoreRing score={70} band="yellow" />);

    const ring = screen.getByRole('img', { name: 'Uyum skoru %70' });
    expect(ring).toBeTruthy();
    expect(screen.getByText('%70').textContent).toBe('%70');
    expect(
      screen.getByText(
        "Uyum skoru, ilandaki zorunlu ve tercih edilen kriterlerin CV'nde ne kadar kanıtlandığına göre hesaplanır. İşe alınma şansı değildir.",
      ),
    ).toBeTruthy();

    const yellowProgress = container.querySelector('[data-band="yellow"]');
    expect(yellowProgress?.getAttribute('stroke')).toBe('#C68D2A');

    rerender(<ScoreRing score={35} band="red" />);
    expect(container.querySelector('[data-band="red"]')?.getAttribute('stroke')).toBe(
      '#B95050',
    );

    rerender(<ScoreRing score={90} band="green" />);
    expect(container.querySelector('[data-band="green"]')?.getAttribute('stroke')).toBe(
      '#248A64',
    );
  });
});

describe('LossTable', () => {
  const requirements: MineRequirement[] = [
    {
      requirement: 'Power BI',
      kind: 'mandatory',
      type: 'skill',
      status: 'missing',
      closest: null,
      similarity: 0,
      evidence: null,
      loss: 37,
    },
    {
      requirement: 'İngilizce (B2)',
      kind: 'preferred',
      type: 'language',
      status: 'level_unknown',
      closest: 'İngilizce (iyi)',
      similarity: 0,
      evidence: null,
      loss: 10,
    },
    {
      requirement: 'Tableau',
      kind: 'preferred',
      type: 'skill',
      status: 'near_miss',
      closest: 'Power Query',
      similarity: 0.72,
      evidence: null,
      loss: 8,
    },
    {
      requirement: 'Python',
      kind: 'mandatory',
      type: 'skill',
      status: 'matched',
      closest: null,
      similarity: 1,
      evidence: 'Python ile raporlama yaptım.',
      loss: 0,
    },
  ];

  const zeroExp: MineExperience = {
    required_years: null,
    found_years: null,
    verified: true,
    multiplier: 1,
    loss: 0,
  };

  it('API sırasını korur, −loss, Zorunlu/Tercih, etiketler ve kayıp notunu gösterir', () => {
    const { container } = render(
      <LossTable requirements={requirements} experience={zeroExp} />,
    );

    expect(screen.getByRole('heading', { name: 'Skoru düşürenler' })).toBeTruthy();

    const rows = Array.from(container.querySelectorAll('[data-loss-row]'));
    expect(rows).toHaveLength(3);
    expect(rows[0].textContent).toContain('−37');
    expect(rows[0].textContent).toContain('Power BI');
    expect(rows[0].textContent).toContain('Zorunlu');
    expect(rows[0].textContent).toContain('Kanıt yok');

    expect(rows[1].textContent).toContain('−10');
    expect(rows[1].textContent).toContain('İngilizce (B2)');
    expect(rows[1].textContent).toContain('Tercih');
    expect(rows[1].textContent).toContain('Dil var, seviye yazmıyor');
    expect(rows[1].textContent).not.toContain('Benzer beceri var');

    expect(rows[2].textContent).toContain('−8');
    expect(rows[2].textContent).toContain('Tableau');
    expect(rows[2].textContent).toContain('Tercih');
    expect(rows[2].textContent).toContain('Benzer beceri var · en yakın: Power Query');

    expect(screen.queryByText(/Deneyim süresi/)).toBeNull();
    expect(container.textContent).not.toContain('Belirsiz');
    expect(
      screen.getByText(
        'Her kayıp tek başına hesaplanır: yalnızca o kriter karşılansaydı skorun ne kadar artacağını gösterir. Kayıpların toplamı aradaki farka eşit olmayabilir. Çok sayıda zorunlu kriter eksikse her birinin payı küçük görünür; bu, önemsiz oldukları anlamına gelmez.',
      ),
    ).toBeTruthy();
  });

  it('deneyim kaybı > 0 ise ilk satırdır ve nedeni yazar, gereksinimlerin API sırasını bozmaz', () => {
    const nonMonotonicReqs: MineRequirement[] = [
      {
        requirement: 'Excel',
        kind: 'preferred',
        type: 'skill',
        status: 'near_miss',
        closest: 'Google Sheets',
        similarity: 0.7,
        evidence: null,
        loss: 8,
      },
      {
        requirement: 'SQL',
        kind: 'mandatory',
        type: 'skill',
        status: 'missing',
        closest: null,
        similarity: 0,
        evidence: null,
        loss: 25,
      },
    ];

    const expLoss: MineExperience = {
      required_years: 3,
      found_years: 0.5,
      verified: true,
      multiplier: 0.88,
      loss: 12,
    };

    const { container } = render(
      <LossTable requirements={nonMonotonicReqs} experience={expLoss} />,
    );

    const rows = Array.from(container.querySelectorAll('[data-loss-row]'));
    expect(rows).toHaveLength(3);
    expect(rows[0].textContent).toContain('Deneyim süresi');
    expect(rows[0].textContent).toContain('−12');
    expect(rows[0].textContent).toContain(
      "İlan 3 yıl deneyim istiyor, CV'nde 0,5 yıl bulundu.",
    );
    expect(rows[1].textContent).toContain('Excel');
    expect(rows[2].textContent).toContain('SQL');
    expect(container.textContent).toContain(
      "Öne çıkan neden: ilan 3 yıl deneyim istiyor, CV'nde yaklaşık 6 ay var.",
    );
  });

  it("CV cümlesinde geçen ama listede olmayan beceriye 'Kanıt yok' demez", () => {
    const jira: MineRequirement = { ...requirements[0], requirement: 'Jira', closest: 'Jira' };
    const { container } = render(<LossTable requirements={[jira]} experience={zeroExp} />);
    expect(container.textContent).toContain("CV'nde geçiyor, beceri listende yok");
    expect(container.textContent).not.toContain('Kanıt yok');
    expect(container.textContent).not.toContain('Öne çıkan neden');
  });

  it('found_years null ise deneyim bulunamadı metnini gösterir', () => {
    const expMissing: MineExperience = {
      required_years: 2,
      found_years: null,
      verified: false,
      multiplier: 0.9,
      loss: 10,
    };

    render(<LossTable requirements={[]} experience={expMissing} />);
    expect(screen.getByText(/CV'nde deneyim süresi bulunamadı\./)).toBeTruthy();
  });
});

describe('MatchedList', () => {
  it('açılınca kanıt cümlelerini ve Kanıt var etiketini gösterir', () => {
    const matched: MineRequirement[] = [
      {
        requirement: 'Python',
        kind: 'mandatory',
        type: 'skill',
        status: 'matched',
        closest: null,
        similarity: 1,
        evidence: 'Python ile haftalık satış raporları hazırladım.',
        loss: 0,
      },
    ];

    render(<MatchedList items={matched} />);
    const toggle = screen.getByRole('button', {
      name: /Karşıladığın kriterler \(1\)/,
    });
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(
      screen.queryByText('Python ile haftalık satış raporları hazırladım.'),
    ).toBeNull();

    fireEvent.click(toggle);
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    expect(
      screen.getByText('Python ile haftalık satış raporları hazırladım.'),
    ).toBeTruthy();
    expect(screen.getByText('Kanıt var')).toBeTruthy();
  });
});

describe('ReadTextView', () => {
  it('kaynak etiketini ve okunan metnin tamamını salt okunur gösterir', () => {
    const onBack = vi.fn();
    const { rerender } = render(
      <ReadTextView
        source="selection"
        text="Örnek Lojistik A.Ş. için seçilen ilan metni."
        onBack={onBack}
      />,
    );

    expect(screen.getByText('Seçtiğin metin')).toBeTruthy();
    expect(
      screen.getByText('Örnek Lojistik A.Ş. için seçilen ilan metni.'),
    ).toBeTruthy();
    expect(
      screen.getByText(
        'Metni düzelt: İlanın metnini sayfada fareyle seç, sonra simgeye tekrar bas.',
      ),
    ).toBeTruthy();

    rerender(
      <ReadTextView
        source="adapter"
        text="Adaptör metni"
        onBack={onBack}
      />,
    );
    expect(screen.getByText('Site okuyucusu')).toBeTruthy();

    rerender(
      <ReadTextView
        source="readability"
        text="Genel metin"
        onBack={onBack}
      />,
    );
    expect(screen.getByText('Genel okuyucu')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Sonuca dön' }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });
});

describe('LoginForm', () => {
  it('giriş alanlarını, Web bağlantısını ve hata mesajlarını gösterir', async () => {
    vi.stubGlobal('chrome', {
      storage: {
        session: {
          get: vi.fn(async () => ({})),
          set: vi.fn(async () => undefined),
          remove: vi.fn(async () => undefined),
        },
      },
    });

    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(JSON.stringify({ code: 'invalid_credentials' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    );

    const onSuccess = vi.fn();
    render(<LoginForm onSuccess={onSuccess} />);

    const webLink = screen.getByRole('link', {
      name: "Hesabın yok mu? Web'de aç",
    });
    expect(webLink.getAttribute('href')).toBe('http://localhost:8000/panel');

    fireEvent.change(screen.getByLabelText('E-posta ya da kullanıcı adı'), {
      target: { value: 'can.yalin@ornek.test' },
    });
    fireEvent.change(screen.getByLabelText('Şifre'), {
      target: { value: 'ornek-sifre-1234' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Giriş yap' }));

    expect(
      await screen.findByText(HATA_MESAJI.invalid_credentials),
    ).toBeTruthy();
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it('WXT_WEB_URL tanımlıysa web bağlantısında onu kullanır', () => {
    vi.stubEnv('WXT_WEB_URL', 'https://web.ornek.test/');
    render(<LoginForm onSuccess={vi.fn()} />);

    const webLink = screen.getByRole('link', {
      name: "Hesabın yok mu? Web'de aç",
    });
    expect(webLink.getAttribute('href')).toBe('https://web.ornek.test');
  });
});

describe('ErrorView ve HataSiniri', () => {
  it('bilinen kodları HATA_MESAJI üzerinden eşler, tanınmayan kodda unknown_error gösterir', () => {
    const { rerender } = render(<ErrorView code="rate_limited" />);
    expect(screen.getByText(HATA_MESAJI.rate_limited)).toBeTruthy();

    rerender(<ErrorView code="bilinmeyen_kod_123" />);
    expect(screen.getByText(HATA_MESAJI.unknown_error)).toBeTruthy();
  });

  it('AC-22: HataSiniri alt bileşen istisnasını yakalar ve dışarı çıkarmaz', () => {
    const consoleErrorSpy = vi
      .spyOn(console, 'error')
      .mockImplementation(() => undefined);

    function PatlayanBilesen(): never {
      throw new Error('Beklenmeyen test hatası');
    }

    render(
      <HataSiniri>
        <PatlayanBilesen />
      </HataSiniri>,
    );

    expect(screen.getByText(HATA_MESAJI.unknown_error)).toBeTruthy();
    consoleErrorSpy.mockRestore();
  });
});
