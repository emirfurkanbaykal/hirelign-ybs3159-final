import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, expect, test } from '@playwright/test';

const BU_DIZIN = path.dirname(fileURLToPath(import.meta.url));
const E2E_UZANTI_YOLU = path.resolve(BU_DIZIN, '../../.output-e2e/chrome-mv3');
const EKRAN_GORUNTUSU_YOLU = path.resolve(
  BU_DIZIN,
  '../../test-results/f2-panel-sonuc.png',
);


/**
 * Playwright'ın beklediği Chromium sürümü kurulu değilse, indirmeden makinede kurulu en yeni
 * Playwright Chromium'unu kullanır (HIRELIGN_E2E_CHROMIUM ile elle de verilebilir).
 */
function chromiumYolu(): string | undefined {
  const elle = process.env.HIRELIGN_E2E_CHROMIUM;
  if (elle) return elle;
  try {
    if (fs.existsSync(chromium.executablePath())) return undefined;
  } catch {
    // varsayılan yol çözülemedi
  }
  const kok =
    process.env.PLAYWRIGHT_BROWSERS_PATH ??
    path.join(process.env.LOCALAPPDATA ?? '', 'ms-playwright');
  if (!fs.existsSync(kok)) return undefined;
  const surumler = fs
    .readdirSync(kok)
    .filter((ad) => /^chromium-\d+$/.test(ad))
    .sort((a, b) => Number(b.split('-')[1]) - Number(a.split('-')[1]));
  for (const ad of surumler) {
    for (const alt of ['chrome-win64/chrome.exe', 'chrome-win/chrome.exe', 'chrome-linux/chrome']) {
      const yol = path.join(kok, ad, alt);
      if (fs.existsSync(yol)) return yol;
    }
  }
  return undefined;
}

interface KayitYaniti {
  analyzeMine: Array<{
    origin: string | null;
    authorization: string | null;
    bodyKeys: string[];
    body: {
      job_text?: unknown;
      source_domain?: unknown;
      language?: unknown;
    };
  }>;
}

test('elle mod ile kurgusal Kariyer.net ilanı analiz edilir ve yan panelde skor gösterilir (AC-38, AC-37)', async () => {
  const motorUrl = process.env.HIRELIGN_E2E_MOTOR_URL;
  const motorPort = process.env.HIRELIGN_E2E_MOTOR_PORT;

  if (!motorUrl || !motorPort) {
    throw new Error(
      'Sahte motor ortam değişkenleri (HIRELIGN_E2E_MOTOR_URL, HIRELIGN_E2E_MOTOR_PORT) eksik.',
    );
  }

  if (!fs.existsSync(path.join(E2E_UZANTI_YOLU, 'manifest.json'))) {
    throw new Error(
      `E2E eklenti derlemesi bulunamadı: ${E2E_UZANTI_YOLU}`,
    );
  }

  await fetch(`${motorUrl}/__e2e/sifirla`, { method: 'POST' });

  const baglam = await chromium.launchPersistentContext('', {
    channel: 'chromium',
    executablePath: chromiumYolu(),
    headless: true,
    args: [
      '--headless=new',
      `--disable-extensions-except=${E2E_UZANTI_YOLU}`,
      `--load-extension=${E2E_UZANTI_YOLU}`,
      '--host-resolver-rules=MAP www.kariyer.net 127.0.0.1',
    ],
  });

  try {
    let [servisIscisi] = baglam.serviceWorkers();
    if (!servisIscisi) {
      servisIscisi = await baglam.waitForEvent('serviceworker');
    }
    const eklentiId = new URL(servisIscisi.url()).host;
    expect(eklentiId.length).toBeGreaterThan(0);

    const ilanSayfasi = await baglam.newPage();
    await ilanSayfasi.goto(
      `http://www.kariyer.net:${motorPort}/ilan/kariyernet`,
      { waitUntil: 'domcontentloaded' },
    );
    await expect(ilanSayfasi.locator('h1.job-title')).toContainText(
      'Tedarik Zinciri Planlama Uzmanı',
    );

    const panelSayfasi = await baglam.newPage();
    // Gerçek yan panel ilan sekmesine bağlı açılır (K2-05); bu testte panel ayrı sekmede açıldığından
    // etkin sekme sorgusu ilan sekmesini döndürür.
    await panelSayfasi.addInitScript((parca) => {
      const asil = chrome.tabs.query.bind(chrome.tabs);
      (chrome.tabs as { query: unknown }).query = (
        sorgu: chrome.tabs.QueryInfo,
        geri: (sekmeler: chrome.tabs.Tab[]) => void,
      ) => {
        if (sorgu.active !== true) return asil(sorgu, geri);
        return asil({}, (hepsi) =>
          geri(hepsi.filter((s) => (s.url ?? '').includes(parca))),
        );
      };
    }, '/ilan/kariyernet');
    await panelSayfasi.goto(`chrome-extension://${eklentiId}/sidepanel.html`, {
      waitUntil: 'domcontentloaded',
    });
    await expect(panelSayfasi.locator('main.panel')).toContainText(
      'Bir iş ilanını açtıktan sonra burada uyumunu göreceksin.',
    );

    const tiklaYaniti = await panelSayfasi.evaluate(async () => {
      const sekmeler = await chrome.tabs.query({});
      const ilanSekmesi = sekmeler.find(
        (sekme) =>
          typeof sekme.url === 'string' &&
          sekme.url.includes('/ilan/kariyernet'),
      );
      if (!ilanSekmesi || typeof ilanSekmesi.id !== 'number') {
        throw new Error('İlan sekmesi chrome.tabs.query ile bulunamadı.');
      }
      return chrome.runtime.sendMessage({
        tur: 'e2e_tikla',
        sekmeId: ilanSekmesi.id,
      });
    });
    expect(tiklaYaniti).toEqual({ ok: true });

    const kullaniciAlani = panelSayfasi.getByLabel(
      'E-posta ya da kullanıcı adı',
    );
    await expect(kullaniciAlani).toBeVisible();
    await kullaniciAlani.fill('can.yalin@ornek.test');
    await panelSayfasi.getByLabel('Şifre').fill('KurgusalSifre-2026!');
    await panelSayfasi.getByRole('button', { name: 'Giriş yap' }).click();

    const panelAlani = panelSayfasi.locator('main.panel');
    await expect(panelAlani).toContainText(/%\s*45|45\s*%/);
    await expect(panelAlani).toContainText('İşe alınma şansı değildir.');
    await expect(panelSayfasi.getByText('Kanıt yok').first()).toBeVisible();
    expect(
      await panelSayfasi.getByText('Kanıt yok').count(),
    ).toBeGreaterThanOrEqual(1);

    fs.mkdirSync(path.dirname(EKRAN_GORUNTUSU_YOLU), { recursive: true });
    await panelSayfasi.screenshot({
      path: EKRAN_GORUNTUSU_YOLU,
      fullPage: true,
    });

    const kayitYaniti = await fetch(`${motorUrl}/__e2e/kayitlar`);
    expect(kayitYaniti.ok).toBe(true);
    const kayitVerisi = (await kayitYaniti.json()) as KayitYaniti;

    expect(kayitVerisi.analyzeMine).toHaveLength(1);
    const istek = kayitVerisi.analyzeMine[0];
    expect(istek.origin).toBe(`chrome-extension://${eklentiId}`);
    expect(istek.authorization).toBe('Bearer e2e-test-jetonu');
    expect(istek.bodyKeys).toEqual([
      'job_text',
      'language',
      'source_domain',
    ]);
    expect(istek.body.source_domain).toBe('kariyer.net');
    expect(typeof istek.body.job_text).toBe('string');

    const gonderilenIlanMetni = istek.body.job_text as string;
    expect(gonderilenIlanMetni).toContain('Tedarik Zinciri Planlama Uzmanı');
    expect(gonderilenIlanMetni).not.toContain('Benzer İlanlar');
    expect(gonderilenIlanMetni).not.toContain('çerezler kullanılmaktadır');

    const depoVerisi = await panelSayfasi.evaluate(async () => {
      const yerel = await chrome.storage.local.get(null);
      const oturum = await chrome.storage.session.get(null);
      return {
        yerelMetin: JSON.stringify(yerel),
        oturumMetin: JSON.stringify(oturum),
      };
    });

    const ilanCumleleri = [
      'depo stok dengesini koruyacak',
      'bölgesel dağıtım rotalarını optimize edecek',
      'Endüstri mühendisliği, işletme veya lojistik yönetimi bölümlerinden mezun',
      'Tedarik Zinciri Planlama Uzmanı',
    ];
    for (const cumle of ilanCumleleri) {
      expect(depoVerisi.yerelMetin).not.toContain(cumle);
      expect(depoVerisi.oturumMetin).not.toContain(cumle);
    }
  } finally {
    await baglam.close();
  }
});
