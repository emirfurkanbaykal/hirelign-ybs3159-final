import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sahteMotorBaslat } from './sahte-motor';

const BU_DIZIN = path.dirname(fileURLToPath(import.meta.url));
const EKLENTI_KOK_DIZINI = path.resolve(BU_DIZIN, '../..');

/**
 * Sahte motoru başlatır ve E2E eklenti paketini ayrı çıktı klasörüne derler.
 */
export default async function globalSetup(): Promise<() => Promise<void>> {
  const motor = await sahteMotorBaslat(0);

  const derlemeSonucu = spawnSync(
    process.execPath,
    [path.join(EKLENTI_KOK_DIZINI, 'node_modules', 'wxt', 'bin', 'wxt.mjs'), 'build'],
    {
      cwd: EKLENTI_KOK_DIZINI,
      env: {
        ...process.env,
        WXT_E2E: '1',
        WXT_ENGINE_URL: motor.url,
      },
      stdio: 'inherit',
    },
  );

  if (derlemeSonucu.error) {
    await motor.kapat();
    throw derlemeSonucu.error;
  }

  if (derlemeSonucu.status !== 0) {
    await motor.kapat();
    throw new Error(
      `E2E eklenti derlemesi başarısız oldu (çıkış kodu: ${derlemeSonucu.status ?? 'bilinmiyor'}).`,
    );
  }

  process.env.HIRELIGN_E2E_MOTOR_URL = motor.url;
  process.env.HIRELIGN_E2E_MOTOR_PORT = String(motor.port);

  return async () => {
    await motor.kapat();
  };
}
