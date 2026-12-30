import fs from 'node:fs';
import http, {
  type IncomingMessage,
  type Server,
  type ServerResponse,
} from 'node:http';
import type { AddressInfo } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const BU_DIZIN = path.dirname(fileURLToPath(import.meta.url));
const KARIYERNET_HTML_YOLU = path.resolve(
  BU_DIZIN,
  '../fixtures/pages/kariyernet.html',
);
const ANALYZE_MINE_KOSULLAR_YOLU = path.resolve(
  BU_DIZIN,
  '../../../contracts/examples/analyze-mine.ok-kosullar.json',
);
const ANALYZE_MINE_ORNEK_YOLU = path.resolve(
  BU_DIZIN,
  '../../../contracts/examples/analyze-mine.ok.json',
);

export interface AnalyzeMineIstekKaydi {
  origin: string | null;
  authorization: string | null;
  bodyKeys: string[];
  body: Record<string, unknown>;
}

export interface KasaIstekKaydi {
  origin: string | null;
  authorization: string | null;
  bodyKeys: string[];
  body: Record<string, unknown>;
}

export interface SahteMotorSunucusu {
  port: number;
  url: string;
  kayitlar: AnalyzeMineIstekKaydi[];
  kasaKayitlari: KasaIstekKaydi[];
  kapat: () => Promise<void>;
}

interface OrnekGereksinim {
  status?: unknown;
  [key: string]: unknown;
}

interface OrnekAnalyzeMineYaniti {
  requirements?: OrnekGereksinim[];
  [key: string]: unknown;
}

function yedekAnalyzeMineYaniti(): OrnekAnalyzeMineYaniti {
  return {
    schema_version: 2,
    posting: {
      job_title: 'Örnek İlan',
      mandatory_skills: ['Python'],
      preferred_skills: ['Tableau'],
      soft_skills: [],
      language_requirements: [],
      other_requirements: [],
      minimum_years_of_experience: null,
      skill_alternatives: [],
      field_of_study: null,
      not_counted: [],
    },
    score: 45,
    band: 'red',
    job: {
      title: 'Tedarik Zinciri Planlama Uzmanı - Örnek Lojistik A.Ş.',
    },
    requirements: [
      {
        requirement: 'Kurumsal kaynak planlama yazılımı',
        kind: 'mandatory',
        type: 'skill',
        status: 'missing',
        closest: null,
        similarity: 0.0,
        evidence: null,
        loss: 35,
      },
      {
        requirement: 'Talep planlama',
        kind: 'mandatory',
        type: 'skill',
        status: 'matched',
        closest: null,
        similarity: 1.0,
        evidence: 'Talep planlama ve stok raporları hazırladım.',
        loss: 0,
      },
    ],
    experience: {
      required_years: 2,
      found_years: 2,
      verified: true,
      multiplier: 1.0,
      loss: 0,
    },
    evidence_version: 'e2e-ornek-surum',
    cache_hit: false,
  };
}

function analyzeMineYanitiniYukle(): OrnekAnalyzeMineYaniti {
  try {
    const ham = fs.readFileSync(ANALYZE_MINE_ORNEK_YOLU, 'utf-8');
    const parsed = JSON.parse(ham) as OrnekAnalyzeMineYaniti;
    const missingVar =
      Array.isArray(parsed.requirements) &&
      parsed.requirements.some((satir) => satir?.status === 'missing');
    if (missingVar) {
      return parsed;
    }
  } catch {
    // Örnek sözleşme okunamazsa kurgusal yedek yanıt kullanılır.
  }
  return yedekAnalyzeMineYaniti();
}

function corsBasliklariniAyarla(
  req: IncomingMessage,
  res: ServerResponse,
): void {
  const origin = req.headers.origin;
  if (typeof origin === 'string' && origin.startsWith('chrome-extension://')) {
    res.setHeader('Access-Control-Allow-Origin', origin);
    res.setHeader('Vary', 'Origin');
  }
  res.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, PUT, OPTIONS');
}

function govdeyiOku(req: IncomingMessage): Promise<string> {
  return new Promise((resolve, reject) => {
    const parcalar: Buffer[] = [];
    req.on('data', (parca: Buffer | string) => {
      parcalar.push(typeof parca === 'string' ? Buffer.from(parca) : parca);
    });
    req.on('end', () => {
      resolve(Buffer.concat(parcalar).toString('utf-8'));
    });
    req.on('error', reject);
  });
}

function jsonYanitGonder(
  res: ServerResponse,
  durumKodu: number,
  veri: unknown,
): void {
  res.writeHead(durumKodu, {
    'Content-Type': 'application/json; charset=utf-8',
  });
  res.end(JSON.stringify(veri));
}

/**
 * E2E testi için 127.0.0.1 üzerinde rastgele boş portta çalışan sahte motor sunucusu başlatır.
 */
export async function sahteMotorBaslat(
  port = 0,
): Promise<SahteMotorSunucusu> {
  const kayitlar: AnalyzeMineIstekKaydi[] = [];
  const kasaKayitlari: KasaIstekKaydi[] = [];
  const varsayilanYanit = analyzeMineYanitiniYukle();
  const kosullarYaniti = JSON.parse(
    fs.readFileSync(ANALYZE_MINE_KOSULLAR_YOLU, 'utf-8'),
  ) as OrnekAnalyzeMineYaniti;
  let analyzeMineYaniti = varsayilanYanit;
  const kariyernetHtml = fs.readFileSync(KARIYERNET_HTML_YOLU, 'utf-8');

  const sunucu: Server = http.createServer(async (req, res) => {
    corsBasliklariniAyarla(req, res);

    if (req.method === 'OPTIONS') {
      res.writeHead(204);
      res.end();
      return;
    }

    const istekUrl = new URL(req.url ?? '/', 'http://127.0.0.1');
    const yol = istekUrl.pathname;

    if (req.method === 'GET' && yol === '/ilan/kariyernet') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(kariyernetHtml);
      return;
    }

    if (req.method === 'POST' && yol === '/api/v1/auth/login') {
      const hamGovde = await govdeyiOku(req);
      const form = new URLSearchParams(hamGovde);
      const kullanici = form.get('username')?.trim() ?? '';
      const sifre = form.get('password') ?? '';

      if (!kullanici || !sifre) {
        jsonYanitGonder(res, 401, { code: 'invalid_credentials' });
        return;
      }

      jsonYanitGonder(res, 200, {
        access_token: 'e2e-test-jetonu',
        token_type: 'bearer',
        expires_in: 3600,
      });
      return;
    }

    if (req.method === 'POST' && yol === '/api/v1/match/analyze-mine') {
      const hamGovde = await govdeyiOku(req);
      let govdeNesne: Record<string, unknown> = {};
      try {
        const parsed: unknown = JSON.parse(hamGovde);
        if (
          typeof parsed === 'object' &&
          parsed !== null &&
          !Array.isArray(parsed)
        ) {
          govdeNesne = parsed as Record<string, unknown>;
        }
      } catch {
        jsonYanitGonder(res, 400, { code: 'request_validation_error' });
        return;
      }

      kayitlar.push({
        origin:
          typeof req.headers.origin === 'string' ? req.headers.origin : null,
        authorization:
          typeof req.headers.authorization === 'string'
            ? req.headers.authorization
            : null,
        bodyKeys: Object.keys(govdeNesne).sort(),
        body: govdeNesne,
      });

      jsonYanitGonder(res, 200, analyzeMineYaniti);
      return;
    }

    if (req.method === 'PUT' && yol === '/api/v1/vault/jobs') {
      const hamGovde = await govdeyiOku(req);
      let govdeNesne: Record<string, unknown> = {};
      try {
        const parsed: unknown = JSON.parse(hamGovde);
        if (
          typeof parsed === 'object' &&
          parsed !== null &&
          !Array.isArray(parsed)
        ) {
          govdeNesne = parsed as Record<string, unknown>;
        }
      } catch {
        jsonYanitGonder(res, 422, { code: 'request_validation_error' });
        return;
      }
      kasaKayitlari.push({
        origin:
          typeof req.headers.origin === 'string' ? req.headers.origin : null,
        authorization:
          typeof req.headers.authorization === 'string'
            ? req.headers.authorization
            : null,
        bodyKeys: Object.keys(govdeNesne).sort(),
        body: govdeNesne,
      });
      jsonYanitGonder(res, 200, { ok: true });
      return;
    }

    if (req.method === 'POST' && yol === '/__e2e/yanit-kosullar') {
      // ?fazla=N: motorun 40'tan fazla olduğu için göstermediği koşul/ifade sayıları (AC-32, AC-45).
      const fazla = Number(istekUrl.searchParams.get('fazla') ?? '0');
      analyzeMineYaniti =
        Number.isInteger(fazla) && fazla > 0
          ? ({
              ...kosullarYaniti,
              unscored_more_count: fazla,
              not_counted_more_count: fazla,
            } as OrnekAnalyzeMineYaniti)
          : kosullarYaniti;
      res.writeHead(204);
      res.end();
      return;
    }

    if (req.method === 'GET' && yol === '/__e2e/kayitlar') {
      jsonYanitGonder(res, 200, { analyzeMine: kayitlar, kasa: kasaKayitlari });
      return;
    }

    if (req.method === 'POST' && yol === '/__e2e/sifirla') {
      kayitlar.length = 0;
      kasaKayitlari.length = 0;
      analyzeMineYaniti = varsayilanYanit;
      res.writeHead(204);
      res.end();
      return;
    }

    jsonYanitGonder(res, 404, { code: 'not_found' });
  });

  await new Promise<void>((resolve, reject) => {
    sunucu.once('error', reject);
    sunucu.listen(port, '127.0.0.1', () => {
      sunucu.off('error', reject);
      resolve();
    });
  });

  const adres = sunucu.address() as AddressInfo;
  const baglananPort = adres.port;

  return {
    port: baglananPort,
    url: `http://127.0.0.1:${baglananPort}`,
    kayitlar,
    kasaKayitlari,
    kapat: () =>
      new Promise<void>((resolve, reject) => {
        sunucu.closeAllConnections?.();
        sunucu.close((hata) => {
          if (hata) {
            reject(hata);
            return;
          }
          resolve();
        });
      }),
  };
}
