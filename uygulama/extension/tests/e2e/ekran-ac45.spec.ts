import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, expect, test } from '@playwright/test';

// F4-AC-45 ekran görüntüleri: motor olmadan web görünümleri (statik sunucu + harness) ve
// sahte motorla panel tek koşullu sonuç. Veri kurgusal: Can Yalın, "Örnek … A.Ş.".

const BU_DIZIN = path.dirname(fileURLToPath(import.meta.url));
const E2E_UZANTI_YOLU = path.resolve(BU_DIZIN, '../../.output-e2e/chrome-mv3');
const WEB_DIZINI = path.resolve(BU_DIZIN, '../../../web');
const HARNESS = path.resolve(BU_DIZIN, '../fixtures/web-harness/harness.html');
const EKRAN_DIZINI = process.env.HIRELIGN_EKRAN_DIZINI
  ? path.resolve(process.env.HIRELIGN_EKRAN_DIZINI)
  : path.resolve(BU_DIZIN, '../../../../hirelign/reports/screens');

const TURLER: Record<string, string> = {
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.html': 'text/html; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
};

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

function ekranYolu(ad: string): string {
  fs.mkdirSync(EKRAN_DIZINI, { recursive: true });
  return path.join(EKRAN_DIZINI, ad);
}

test('web görünümleri kısa veriyle: liste, kariyer, skor bölümü (AC-45)', async () => {
  const sunucu = http.createServer((req, res) => {
    const yol = new URL(req.url ?? '/', 'http://127.0.0.1').pathname;
    const dosya =
      yol === '/harness.html'
        ? HARNESS
        : path.join(WEB_DIZINI, path.normalize(yol).replace(/^([/\\])+/, ''));
    if (!dosya.startsWith(WEB_DIZINI) && dosya !== HARNESS) {
      res.writeHead(403).end();
      return;
    }
    fs.readFile(dosya, (hata, veri) => {
      if (hata) {
        res.writeHead(404).end();
        return;
      }
      res.writeHead(200, { 'content-type': TURLER[path.extname(dosya)] ?? 'application/octet-stream' });
      res.end(veri);
    });
  });
  await new Promise<void>((coz) => sunucu.listen(0, '127.0.0.1', coz));
  const port = (sunucu.address() as { port: number }).port;
  const tarayici = await chromium.launch({ executablePath: chromiumYolu(), headless: true });
  try {
    const sayfa = await tarayici.newPage({ viewport: { width: 760, height: 900 } });
    const sahneler: Array<[string, string, string]> = [
      ['liste', 'F4-web-liste.png', 'Kaydettiğin ilanlar'],
      ['kariyer', 'F4-web-kariyer.png', ''],
      ['analiz', 'F4-web-analiz.png', 'Karşılanan kriterler'],
    ];
    for (const [sahne, dosya, metin] of sahneler) {
      await sayfa.goto(`http://127.0.0.1:${port}/harness.html#${sahne}`);
      await sayfa.reload();
      await sayfa.waitForSelector('body[data-hazir="1"]');
      if (metin) await expect(sayfa.locator('main')).toContainText(metin);
      if (sahne === 'analiz') {
        await expect(sayfa.locator('table tbody tr')).toHaveCount(1);
        await expect(sayfa.locator('ul.met li')).toHaveCount(1);
      }
      await sayfa.screenshot({ path: ekranYolu(dosya), fullPage: true });
    }
  } finally {
    await tarayici.close();
    sunucu.close();
  }
});

test('panel tek koşullu sonuç ve "ve N koşul daha" (AC-45, AC-32)', async () => {
  const motorUrl = process.env.HIRELIGN_E2E_MOTOR_URL;
  const motorPort = process.env.HIRELIGN_E2E_MOTOR_PORT;
  if (!motorUrl || !motorPort) throw new Error('Sahte motor ortam değişkenleri eksik.');
  await fetch(`${motorUrl}/__e2e/sifirla`, { method: 'POST' });
  await fetch(`${motorUrl}/__e2e/yanit-kosullar?fazla=5`, { method: 'POST' });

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
    let [isci] = baglam.serviceWorkers();
    if (!isci) isci = await baglam.waitForEvent('serviceworker');
    const eklentiId = new URL(isci.url()).host;

    const ilan = await baglam.newPage();
    await ilan.goto(`http://www.kariyer.net:${motorPort}/ilan/kariyernet`, {
      waitUntil: 'domcontentloaded',
    });
    const panel = await baglam.newPage();
    await panel.setViewportSize({ width: 400, height: 1000 });
    await panel.addInitScript((parca) => {
      const asil = chrome.tabs.query.bind(chrome.tabs);
      (chrome.tabs as { query: unknown }).query = (
        sorgu: chrome.tabs.QueryInfo,
        geri: (sekmeler: chrome.tabs.Tab[]) => void,
      ) => {
        if (sorgu.active !== true) return asil(sorgu, geri);
        return asil({}, (hepsi) => geri(hepsi.filter((s) => (s.url ?? '').includes(parca))));
      };
    }, '/ilan/kariyernet');
    await panel.goto(`chrome-extension://${eklentiId}/sidepanel.html`, { waitUntil: 'domcontentloaded' });
    await expect(panel.locator('main.panel')).toContainText('Bir iş ilanını açtıktan sonra');
    await panel.evaluate(async () => {
      const sekmeler = await chrome.tabs.query({});
      const s = sekmeler.find((x) => typeof x.url === 'string' && x.url.includes('/ilan/kariyernet'));
      if (!s || typeof s.id !== 'number') throw new Error('İlan sekmesi yok.');
      return chrome.runtime.sendMessage({ tur: 'e2e_tikla', sekmeId: s.id });
    });
    await panel.getByLabel('E-posta ya da kullanıcı adı').fill('can.yalin@ornek.test');
    await panel.getByLabel('Şifre').fill('KurgusalSifre-2026!');
    await panel.getByRole('button', { name: 'Giriş yap' }).click();

    const alan = panel.locator('main.panel');
    await expect(alan).toContainText('İşe alınma şansı değildir.');
    await expect(alan).toContainText('ve 5 koşul daha');
    await expect(alan).toContainText('ve 5 ifade daha');
    await panel.screenshot({ path: ekranYolu('F4-panel-tek-kosul.png'), fullPage: true });
  } finally {
    await baglam.close();
  }
});
