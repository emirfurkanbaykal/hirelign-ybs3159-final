import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import backgroundEntry, {
  MESGUL_ZAMAN_ASIMI_MS,
  PANEL_PORT_ADI,
  arkaPlanDurumuOlustur,
  mesajiIsle,
  panelBaglantisiniIsle,
  simgeTiklandi,
  type ArkaPlanDurumu,
} from '../../entrypoints/background';
import type { ReadResult } from '../../src/lib/reading/read';

const EKLENTI_ID = 'eklenti-kimligi';

interface SahteChrome {
  action: {
    onClicked: {
      addListener: ReturnType<typeof vi.fn>;
    };
  };
  sidePanel: {
    open: ReturnType<typeof vi.fn>;
    setPanelBehavior: ReturnType<typeof vi.fn>;
  };
  scripting: {
    executeScript: ReturnType<typeof vi.fn>;
  };
  runtime: {
    id: string;
    sendMessage: ReturnType<typeof vi.fn>;
    onMessage: {
      addListener: ReturnType<typeof vi.fn>;
    };
    onConnect: {
      addListener: ReturnType<typeof vi.fn>;
    };
  };
  tabs: {
    get: ReturnType<typeof vi.fn>;
    query: ReturnType<typeof vi.fn>;
    onRemoved: {
      addListener: ReturnType<typeof vi.fn>;
    };
  };
  storage: {
    local: {
      get: ReturnType<typeof vi.fn>;
      set: ReturnType<typeof vi.fn>;
    };
    session: {
      get: ReturnType<typeof vi.fn>;
      set: ReturnType<typeof vi.fn>;
    };
  };
}

function sahteChromeKur(): SahteChrome {
  const sahteChrome: SahteChrome = {
    action: {
      onClicked: {
        addListener: vi.fn(),
      },
    },
    sidePanel: {
      open: vi.fn().mockResolvedValue(undefined),
      setPanelBehavior: vi.fn().mockResolvedValue(undefined),
    },
    scripting: {
      executeScript: vi.fn(),
    },
    runtime: {
      id: EKLENTI_ID,
      sendMessage: vi.fn().mockResolvedValue(undefined),
      onMessage: {
        addListener: vi.fn(),
      },
      onConnect: {
        addListener: vi.fn(),
      },
    },
    tabs: {
      get: vi.fn(),
      query: vi.fn().mockResolvedValue([]),
      onRemoved: {
        addListener: vi.fn(),
      },
    },
    storage: {
      local: {
        get: vi.fn(),
        set: vi.fn(),
      },
      session: {
        get: vi.fn(),
        set: vi.fn(),
      },
    },
  };

  vi.stubGlobal('chrome', sahteChrome);
  return sahteChrome;
}

const ORNEK_OKUMA: ReadResult = {
  source: 'readability',
  title: 'Frontend Developer',
  company: 'Acme',
  text: 'Aranan nitelikler: TypeScript ve React deneyimi.',
  domain: 'acme.com',
};

describe('arka plan elle mod akışı (AC-32, AC-42, V2-11)', () => {
  let chromeMock: SahteChrome;
  let durum: ArkaPlanDurumu;

  beforeEach(() => {
    chromeMock = sahteChromeKur();
    durum = arkaPlanDurumuOlustur();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it('AC-42: setPanelBehavior({openPanelOnActionClick:true}) çağırmaz, action.onClicked dinleyicisi ekler', () => {
    backgroundEntry.main();

    expect(chromeMock.sidePanel.setPanelBehavior).not.toHaveBeenCalled();
    expect(chromeMock.action.onClicked.addListener).toHaveBeenCalledTimes(1);
    expect(chromeMock.runtime.onMessage.addListener).toHaveBeenCalledTimes(1);
    expect(chromeMock.runtime.onConnect.addListener).toHaveBeenCalledTimes(1);
  });

  it('tıklamada sidePanel.open hiçbir await ten önce ve executeScript etkin sekme için bir kez çağrılır', async () => {
    let cozul!: (sonuc: Array<{ result: ReadResult }>) => void;
    chromeMock.scripting.executeScript.mockImplementation(
      () =>
        new Promise<Array<{ result: ReadResult }>>((resolve) => {
          cozul = resolve;
        }),
    );

    const sekme = {
      id: 42,
      url: 'https://www.linkedin.com/jobs/view/123',
    } as chrome.tabs.Tab;

    const akisSozu = simgeTiklandi(sekme, durum);

    // Kullanıcı hareketi içinde, executeScript beklenmeden önce açılmış olmalı
    expect(chromeMock.sidePanel.open).toHaveBeenCalledTimes(1);
    expect(chromeMock.sidePanel.open).toHaveBeenCalledWith({ tabId: 42 });
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(1);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledWith({
      target: { tabId: 42 },
      files: ['reader.js'],
    });

    const openSirasi = chromeMock.sidePanel.open.mock.invocationCallOrder[0];
    const execSirasi =
      chromeMock.scripting.executeScript.mock.invocationCallOrder[0];
    expect(openSirasi).toBeLessThan(execSirasi);

    cozul([{ result: ORNEK_OKUMA }]);
    await akisSozu;

    // Sonuç bellekte tutulur, chrome.storage kullanılmaz
    expect(chromeMock.storage.local.set).not.toHaveBeenCalled();
    expect(chromeMock.storage.session.set).not.toHaveBeenCalled();

    // yeni_okuma yayını yapılır
    expect(chromeMock.runtime.sendMessage).toHaveBeenCalledWith({
      tur: 'yeni_okuma',
      kayit: {
        durum: 'hazir',
        sekmeId: 42,
        baglanti: 'https://www.linkedin.com/jobs/view/123',
        sonuc: ORNEK_OKUMA,
      },
    });

    // Panel açılınca okuma_sonucunu_al ile ister
    const yanit = mesajiIsle(
      { tur: 'okuma_sonucunu_al', sekmeId: 42 },
      { id: EKLENTI_ID },
      EKLENTI_ID,
      durum,
    );
    expect(yanit).toEqual({
      ok: true,
      kayit: {
        durum: 'hazir',
        sekmeId: 42,
        baglanti: 'https://www.linkedin.com/jobs/view/123',
        sonuc: ORNEK_OKUMA,
      },
    });
  });

  it('sekme meşgulken ikinci tıklama ikinci okuma/analiz başlatmaz; analiz_bitti ve başka sekme bağımsız çalışır', async () => {
    chromeMock.scripting.executeScript.mockResolvedValue([{ result: ORNEK_OKUMA }]);

    const sekme1 = { id: 1, url: 'https://acme.com/ilan/1' } as chrome.tabs.Tab;
    const sekme2 = { id: 2, url: 'https://acme.com/ilan/2' } as chrome.tabs.Tab;

    await simgeTiklandi(sekme1, durum);
    // Aynı sekme analiz sürerken tekrar tıklanırsa ikinci okuma başlamaz
    await simgeTiklandi(sekme1, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(1);

    // Farklı sekme kendi meşgul durumuna sahiptir
    await simgeTiklandi(sekme2, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(2);
    expect(chromeMock.scripting.executeScript).toHaveBeenLastCalledWith({
      target: { tabId: 2 },
      files: ['reader.js'],
    });

    // Güvenilmeyen gönderenden gelen analiz_bitti reddedilir
    const reddedilen = mesajiIsle(
      { tur: 'analiz_bitti', sekmeId: 1 },
      { id: EKLENTI_ID, tab: sekme1 },
      EKLENTI_ID,
      durum,
    );
    expect(reddedilen).toBeNull();

    // Hala meşgul olduğu için tıklama yeni okuma başlatmaz
    await simgeTiklandi(sekme1, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(2);

    // Panelden gelen geçerli analiz_bitti meşgul durumunu temizler
    const kabulEdilen = mesajiIsle(
      { tur: 'analiz_bitti', sekmeId: 1 },
      { id: EKLENTI_ID },
      EKLENTI_ID,
      durum,
    );
    expect(kabulEdilen).toEqual({ ok: true });

    await simgeTiklandi(sekme1, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(3);
  });

  it('90 saniye zaman aşımı dolunca sekme meşgul durumu düşer', async () => {
    vi.useFakeTimers();
    chromeMock.scripting.executeScript.mockResolvedValue([{ result: ORNEK_OKUMA }]);

    const sekme = { id: 7, url: 'https://acme.com/ilan/7' } as chrome.tabs.Tab;

    await simgeTiklandi(sekme, durum);
    await simgeTiklandi(sekme, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(MESGUL_ZAMAN_ASIMI_MS - 1);
    await simgeTiklandi(sekme, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(1);
    await simgeTiklandi(sekme, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(2);
  });

  it('http(s) dışı sekmede executeScript çağırmaz, paneli açar ve desteklenmeyen_sayfa sonucu yayar', async () => {
    const sekme = {
      id: 9,
      url: 'chrome://extensions',
    } as chrome.tabs.Tab;

    await simgeTiklandi(sekme, durum);

    expect(chromeMock.sidePanel.open).toHaveBeenCalledTimes(1);
    expect(chromeMock.sidePanel.open).toHaveBeenCalledWith({ tabId: 9 });
    expect(chromeMock.scripting.executeScript).not.toHaveBeenCalled();

    const beklenenKayit = {
      durum: 'desteklenmeyen_sayfa',
      sekmeId: 9,
      neden: 'non_http',
      sonuc: {
        source: 'unsupported',
        title: null,
        company: null,
        text: '',
        domain: 'unknown',
        reason: 'non_http',
      },
    };

    expect(chromeMock.runtime.sendMessage).toHaveBeenCalledWith({
      tur: 'yeni_okuma',
      kayit: beklenenKayit,
    });

    const yanit = mesajiIsle(
      { tur: 'okuma_sonucunu_al', sekmeId: 9 },
      { id: EKLENTI_ID },
      EKLENTI_ID,
      durum,
    );
    expect(yanit).toEqual({ ok: true, kayit: beklenenKayit });
  });

  it('background fetch çağırmaz', async () => {
    const fetchTaklit = vi.fn();
    vi.stubGlobal('fetch', fetchTaklit);
    chromeMock.scripting.executeScript.mockResolvedValue([{ result: ORNEK_OKUMA }]);

    const sekme = { id: 12, url: 'https://acme.com/ilan/12' } as chrome.tabs.Tab;
    await simgeTiklandi(sekme, durum);

    expect(fetchTaklit).not.toHaveBeenCalled();
  });

  it('V2-11: üretim modunda e2e_tikla desteklenmez, WXT_E2E=1 iken yalnız güvenilir gönderen ile çalışır', async () => {
    chromeMock.tabs.get.mockResolvedValue({
      id: 55,
      url: 'http://127.0.0.1:4173/ilan.html',
    } as chrome.tabs.Tab);
    chromeMock.scripting.executeScript.mockResolvedValue([{ result: ORNEK_OKUMA }]);

    // Üretim modunda (WXT_E2E yok)
    const uretimYaniti = mesajiIsle(
      { tur: 'e2e_tikla', sekmeId: 55 },
      { id: EKLENTI_ID },
      EKLENTI_ID,
      durum,
    );
    expect(uretimYaniti).toEqual({ ok: false, kod: 'desteklenmeyen_mesaj' });
    expect(chromeMock.tabs.get).not.toHaveBeenCalled();

    // E2E modunda
    vi.stubEnv('WXT_E2E', '1');

    // İçerik betiğinden (tab tanımlı) gelirse reddedilir
    expect(
      mesajiIsle(
        { tur: 'e2e_tikla', sekmeId: 55 },
        { id: EKLENTI_ID, tab: { id: 55 } as chrome.tabs.Tab },
        EKLENTI_ID,
        durum,
      ),
    ).toBeNull();

    // Eklenti sayfasından gelirse tıklama akışını tetikler
    const e2eYanit = mesajiIsle(
      { tur: 'e2e_tikla', sekmeId: 55 },
      { id: EKLENTI_ID },
      EKLENTI_ID,
      durum,
    );
    expect(e2eYanit).toEqual({ ok: true });

    await vi.waitFor(() => {
      expect(chromeMock.tabs.get).toHaveBeenCalledWith(55);
      expect(chromeMock.scripting.executeScript).toHaveBeenCalledWith({
        target: { tabId: 55 },
        files: ['reader.js'],
      });
    });
  });

  it('AC-37: okuma_sonucunu_al bir kez yanıtlandıktan sonra ikinci çağrı null döner', async () => {
    chromeMock.scripting.executeScript.mockResolvedValue([{ result: ORNEK_OKUMA }]);
    const sekme = { id: 42, url: 'https://acme.com/ilan/42' } as chrome.tabs.Tab;

    await simgeTiklandi(sekme, durum);

    const ilkYanit = mesajiIsle(
      { tur: 'okuma_sonucunu_al', sekmeId: 42 },
      { id: EKLENTI_ID },
      EKLENTI_ID,
      durum,
    );
    expect(ilkYanit).toEqual({
      ok: true,
      kayit: {
        durum: 'hazir',
        sekmeId: 42,
        baglanti: 'https://acme.com/ilan/42',
        sonuc: ORNEK_OKUMA,
      },
    });

    const ikinciYanit = mesajiIsle(
      { tur: 'okuma_sonucunu_al', sekmeId: 42 },
      { id: EKLENTI_ID },
      EKLENTI_ID,
      durum,
    );
    expect(ikinciYanit).toEqual({ ok: true, kayit: null });
  });

  it('AC-37: yeni_okuma panelce alındığı bildirildiğinde, analiz_bitti ve zaman aşımında kayıt silinir', async () => {
    vi.useFakeTimers();
    chromeMock.scripting.executeScript.mockResolvedValue([{ result: ORNEK_OKUMA }]);

    // 1) yeni_okuma_alindi mesajı kaydı siler
    const sekme1 = { id: 101, url: 'https://acme.com/ilan/101' } as chrome.tabs.Tab;
    await simgeTiklandi(sekme1, durum);
    expect(
      mesajiIsle(
        { tur: 'yeni_okuma_alindi', sekmeId: 101 },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toEqual({ ok: true });
    expect(
      mesajiIsle(
        { tur: 'okuma_sonucunu_al', sekmeId: 101 },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toEqual({ ok: true, kayit: null });

    // 2) sendMessage onayı ({ ok: true }) kaydı siler
    chromeMock.runtime.sendMessage.mockResolvedValueOnce({ ok: true });
    const sekme2 = { id: 102, url: 'https://acme.com/ilan/102' } as chrome.tabs.Tab;
    await simgeTiklandi(sekme2, durum);
    expect(
      mesajiIsle(
        { tur: 'okuma_sonucunu_al', sekmeId: 102 },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toEqual({ ok: true, kayit: null });

    // 3) analiz_bitti kaydı siler
    const sekme3 = { id: 103, url: 'https://acme.com/ilan/103' } as chrome.tabs.Tab;
    await simgeTiklandi(sekme3, durum);
    expect(
      mesajiIsle(
        { tur: 'analiz_bitti', sekmeId: 103 },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toEqual({ ok: true });
    expect(
      mesajiIsle(
        { tur: 'okuma_sonucunu_al', sekmeId: 103 },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toEqual({ ok: true, kayit: null });

    // 4) 90s zaman aşımı kilitle birlikte kaydı da siler
    const sekme4 = { id: 104, url: 'https://acme.com/ilan/104' } as chrome.tabs.Tab;
    await simgeTiklandi(sekme4, durum);
    vi.advanceTimersByTime(MESGUL_ZAMAN_ASIMI_MS);
    expect(
      mesajiIsle(
        { tur: 'okuma_sonucunu_al', sekmeId: 104 },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toEqual({ ok: true, kayit: null });
  });

  it('AC-37: hirelign-panel portu yalnız güvenilir gönderenden kabul edilir; port koptuğunda kilit hemen düşer ve kayıt silinir', async () => {
    chromeMock.scripting.executeScript.mockResolvedValue([{ result: ORNEK_OKUMA }]);

    function sahtePortOlustur(
      name: string,
      sender?: chrome.runtime.MessageSender,
    ) {
      let mesajDinleyici: ((mesaj: unknown) => void) | undefined;
      let kopmaDinleyici: (() => void) | undefined;

      const port = {
        name,
        sender,
        disconnect: vi.fn(),
        postMessage: vi.fn(),
        onMessage: {
          addListener: vi.fn((fn: (mesaj: unknown) => void) => {
            mesajDinleyici = fn;
          }),
        },
        onDisconnect: {
          addListener: vi.fn((fn: () => void) => {
            kopmaDinleyici = fn;
          }),
        },
      } as unknown as chrome.runtime.Port;

      return {
        port,
        mesajGonder: (m: unknown) => mesajDinleyici?.(m),
        kopar: () => kopmaDinleyici?.(),
      };
    }

    // Yanlış port adı yoksayılır
    const yanlisAd = sahtePortOlustur('baska-port', { id: EKLENTI_ID });
    expect(panelBaglantisiniIsle(yanlisAd.port, EKLENTI_ID, durum)).toBe(false);

    // Güvenilmeyen gönderen (sender yok, yanlış id veya tab var) reddedilir
    const gonderensiz = sahtePortOlustur(PANEL_PORT_ADI, undefined);
    expect(panelBaglantisiniIsle(gonderensiz.port, EKLENTI_ID, durum)).toBe(
      false,
    );
    expect(gonderensiz.port.disconnect).toHaveBeenCalledTimes(1);

    const sekmeli = sahtePortOlustur(PANEL_PORT_ADI, {
      id: EKLENTI_ID,
      tab: { id: 1 } as chrome.tabs.Tab,
    });
    expect(panelBaglantisiniIsle(sekmeli.port, EKLENTI_ID, durum)).toBe(false);
    expect(sekmeli.port.disconnect).toHaveBeenCalledTimes(1);

    const yanlisId = sahtePortOlustur(PANEL_PORT_ADI, { id: 'baska-eklenti' });
    expect(panelBaglantisiniIsle(yanlisId.port, EKLENTI_ID, durum)).toBe(false);
    expect(yanlisId.port.disconnect).toHaveBeenCalledTimes(1);

    // Güvenilir port bağlanır; port kopunca meşgul kilidi hemen düşer ve okuma kaydı silinir
    const sekme = { id: 77, url: 'https://acme.com/ilan/77' } as chrome.tabs.Tab;
    await simgeTiklandi(sekme, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(1);

    // Meşgulken tekrar tıklama yeni okuma başlatmaz
    await simgeTiklandi(sekme, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(1);

    const guvenilir = sahtePortOlustur(PANEL_PORT_ADI, { id: EKLENTI_ID });
    expect(panelBaglantisiniIsle(guvenilir.port, EKLENTI_ID, durum)).toBe(true);

    // Port koptuğunda kilit hemen düşer ve kayıt silinir
    guvenilir.kopar();

    expect(
      mesajiIsle(
        { tur: 'okuma_sonucunu_al', sekmeId: 77 },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toEqual({ ok: true, kayit: null });

    await simgeTiklandi(sekme, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(2);

    // İki farklı panel bağlantısı kendi sekmelerinin kilidini bağımsız tutar
    const sekmeA = { id: 78, url: 'https://acme.com/ilan/78' } as chrome.tabs.Tab;
    const sekmeB = { id: 79, url: 'https://acme.com/ilan/79' } as chrome.tabs.Tab;
    await simgeTiklandi(sekmeA, durum);
    await simgeTiklandi(sekmeB, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(4);

    const portA = sahtePortOlustur(PANEL_PORT_ADI, { id: EKLENTI_ID });
    const portB = sahtePortOlustur(PANEL_PORT_ADI, { id: EKLENTI_ID });
    panelBaglantisiniIsle(portA.port, EKLENTI_ID, durum);
    panelBaglantisiniIsle(portB.port, EKLENTI_ID, durum);

    portA.mesajGonder({ tur: 'okuma_sonucunu_al', sekmeId: 78 });
    portB.mesajGonder({ tur: 'okuma_sonucunu_al', sekmeId: 79 });

    expect(portA.port.postMessage).toHaveBeenCalledWith({
      ok: true,
      kayit: {
        durum: 'hazir',
        sekmeId: 78,
        baglanti: 'https://acme.com/ilan/78',
        sonuc: ORNEK_OKUMA,
      },
    });

    portA.kopar();

    // sekmeA kilidi düşmüştür, sekmeB hala meşguldür
    await simgeTiklandi(sekmeA, durum);
    await simgeTiklandi(sekmeB, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(5);
    expect(chromeMock.scripting.executeScript).toHaveBeenLastCalledWith({
      target: { tabId: 78 },
      files: ['reader.js'],
    });
  });

  it('sekmeId olmadan gelen okuma_sonucunu_al ve analiz_bitti son etkin sekmeye düşmez ve reddedilir', async () => {
    chromeMock.scripting.executeScript.mockResolvedValue([{ result: ORNEK_OKUMA }]);
    const sekme = { id: 88, url: 'https://acme.com/ilan/88' } as chrome.tabs.Tab;

    await simgeTiklandi(sekme, durum);

    expect(
      mesajiIsle(
        { tur: 'okuma_sonucunu_al' },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toBeNull();

    expect(
      mesajiIsle(
        { tur: 'analiz_bitti' },
        { id: EKLENTI_ID },
        EKLENTI_ID,
        durum,
      ),
    ).toBeNull();

    // Geçersiz analiz_bitti kilidi düşürmemiş olmalı
    await simgeTiklandi(sekme, durum);
    expect(chromeMock.scripting.executeScript).toHaveBeenCalledTimes(1);

    // runtime.onMessage dinleyicisi de sekmeId'siz okuma_sonucunu_al için tabs.query'ye düşmez
    backgroundEntry.main();
    const dinleyici = chromeMock.runtime.onMessage.addListener.mock
      .calls[0]?.[0] as (
      mesaj: unknown,
      gonderen: chrome.runtime.MessageSender,
      yanitla: (yanit: unknown) => void,
    ) => boolean;
    const yanitla = vi.fn();
    const asenkron = dinleyici(
      { tur: 'okuma_sonucunu_al' },
      { id: EKLENTI_ID },
      yanitla,
    );

    expect(asenkron).toBe(false);
    expect(chromeMock.tabs.query).not.toHaveBeenCalled();
    expect(yanitla).not.toHaveBeenCalled();
  });
});
