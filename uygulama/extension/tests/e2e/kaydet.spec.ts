import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, expect, test } from '@playwright/test';

const BU_DIZIN = path.dirname(fileURLToPath(import.meta.url));
const E2E_UZANTI_YOLU = path.resolve(BU_DIZIN, '../../.output-e2e/chrome-mv3');
const KARIYERNET_HTML_YOLU = path.resolve(
  BU_DIZIN,
  '../fixtures/pages/kariyernet.html',
);

/**
 * Ekran görüntüsü hedefi: HIRELIGN_EKRAN_DIZINI verilmişse orası; yoksa test dizininden yukarı
 * çıkarak kardeş `hirelign/reports/screens` klasörü aranır. Bulunamazsa görüntü atlanır
 * (yol derinliğine bağlı sabit göreli yol yok).
 */
function ekranGoruntusuYolu(): string | null {
  const elle = process.env.HIRELIGN_EKRAN_DIZINI;
  if (elle) return path.resolve(elle, 'F3-panel-kaydedildi.png');
  let dizin = BU_DIZIN;
  for (;;) {
    const aday = path.join(dizin, 'hirelign', 'reports');
    if (fs.existsSync(aday)) return path.join(aday, 'screens', 'F3-panel-kaydedildi.png');
    const ust = path.dirname(dizin);
    if (ust === dizin) return null;
    dizin = ust;
  }
}
const ILAN_ADRESI =
  'https://www.kariyer.net/is-ilani/ornek-lojistik-as-tedarik-zinciri-planlama-uzmani-1234567';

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

interface Kayitlar {
  analyzeMine: Array<{ bodyKeys: string[] }>;
  kasa: Array<{
    origin: string | null;
    authorization: string | null;
    bodyKeys: string[];
    body: { url?: unknown; analysis?: unknown } & Record<string, unknown>;
  }>;
}

test('elle mod, sonuç, İlanı kaydet: PUT vault/jobs ve Kaydedildi (AC-51, AC-31)', async () => {
  const motorUrl = process.env.HIRELIGN_E2E_MOTOR_URL;
  if (!motorUrl) {
    throw new Error('Sahte motor ortam değişkeni (HIRELIGN_E2E_MOTOR_URL) eksik.');
  }
  if (!fs.existsSync(path.join(E2E_UZANTI_YOLU, 'manifest.json'))) {
    throw new Error(`E2E eklenti derlemesi bulunamadı: ${E2E_UZANTI_YOLU}`);
  }

  await fetch(`${motorUrl}/__e2e/sifirla`, { method: 'POST' });
  await fetch(`${motorUrl}/__e2e/yanit-kosullar`, { method: 'POST' });
  const ilanHtml = fs.readFileSync(KARIYERNET_HTML_YOLU, 'utf-8');

  const baglam = await chromium.launchPersistentContext('', {
    channel: 'chromium',
    executablePath: chromiumYolu(),
    headless: true,
    args: [
      '--headless=new',
      `--disable-extensions-except=${E2E_UZANTI_YOLU}`,
      `--load-extension=${E2E_UZANTI_YOLU}`,
    ],
  });

  try {
    await baglam.route('https://www.kariyer.net/**', async (rota) => {
      await rota.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: ilanHtml,
      });
    });

    let [servisIscisi] = baglam.serviceWorkers();
    if (!servisIscisi) {
      servisIscisi = await baglam.waitForEvent('serviceworker');
    }
    const eklentiId = new URL(servisIscisi.url()).host;

    const ilanSayfasi = await baglam.newPage();
    await ilanSayfasi.goto(`${ILAN_ADRESI}?utm_source=x#bolum`, {
      waitUntil: 'domcontentloaded',
    });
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
    }, '/is-ilani/');
    await panelSayfasi.setViewportSize({ width: 420, height: 1000 });
    await panelSayfasi.goto(`chrome-extension://${eklentiId}/sidepanel.html`, {
      waitUntil: 'domcontentloaded',
    });

    const tiklaYaniti = await panelSayfasi.evaluate(async () => {
      const sekmeler = await chrome.tabs.query({});
      const ilanSekmesi = sekmeler.find(
        (sekme) =>
          typeof sekme.url === 'string' && sekme.url.includes('/is-ilani/'),
      );
      if (!ilanSekmesi || typeof ilanSekmesi.id !== 'number') {
        throw new Error('İlan sekmesi bulunamadı.');
      }
      return chrome.runtime.sendMessage({
        tur: 'e2e_tikla',
        sekmeId: ilanSekmesi.id,
      });
    });
    expect(tiklaYaniti).toEqual({ ok: true });

    await panelSayfasi
      .getByLabel('E-posta ya da kullanıcı adı')
      .fill('can.yalin@ornek.test');
    await panelSayfasi.getByLabel('Şifre').fill('KurgusalSifre-2026!');
    await panelSayfasi.getByRole('button', { name: 'Giriş yap' }).click();

    const panelAlani = panelSayfasi.locator('main.panel');
    await expect(panelAlani).toContainText('İşe alınma şansı değildir.');
    await expect(panelAlani).toContainText('Başvurup başvurmamak senin kararın.');
    await expect(panelAlani).toContainText('Skora girmeyen koşullar');
    await expect(panelAlani).toContainText('Öğrenci veya mezun olmak');

    const kaydetDugmesi = panelSayfasi.getByRole('button', {
      name: 'İlanı kaydet',
    });
    await expect(kaydetDugmesi).toBeEnabled();
    await kaydetDugmesi.click();

    await expect(panelAlani).toContainText('Kaydedildi');
    await expect(panelAlani).toContainText('Kayıtlı ilanlarını web\'de gör');

    const ekranYolu = ekranGoruntusuYolu();
    if (ekranYolu !== null) {
      fs.mkdirSync(path.dirname(ekranYolu), { recursive: true });
      await panelSayfasi.screenshot({ path: ekranYolu, fullPage: true });
    }

    const yanit = await fetch(`${motorUrl}/__e2e/kayitlar`);
    const kayitlar = (await yanit.json()) as Kayitlar;

    expect(kayitlar.analyzeMine).toHaveLength(1);
    expect(kayitlar.analyzeMine[0].bodyKeys).toEqual([
      'job_text',
      'language',
      'source_domain',
    ]);

    expect(kayitlar.kasa).toHaveLength(1);
    const kayit = kayitlar.kasa[0];
    expect(kayit.origin).toBe(`chrome-extension://${eklentiId}`);
    expect(kayit.authorization).toBe('Bearer e2e-test-jetonu');
    expect(kayit.bodyKeys).toEqual(['analysis', 'company', 'posting', 'title', 'url']);
    expect(kayit.body.url).toBe(`${ILAN_ADRESI}?utm_source=x`);
    expect(String(kayit.body.url)).toMatch(/^https:\/\//);
    expect(String(kayit.body.url)).not.toContain('#');
    expect(JSON.stringify(kayit.body)).not.toContain('evidence');

    const depo = await panelSayfasi.evaluate(async () => {
      const yerel = await chrome.storage.local.get(null);
      const oturum = await chrome.storage.session.get(null);
      return JSON.stringify(yerel) + JSON.stringify(oturum);
    });
    for (const yasak of [
      'kariyer.net/is-ilani',
      'depo stok dengesini koruyacak',
      'Tedarik Zinciri Planlama Uzmanı',
      '"score"',
    ]) {
      expect(depo).not.toContain(yasak);
    }
  } finally {
    await baglam.close();
  }
});
