import { defineConfig, type UserManifest } from 'wxt';

const VARSAYILAN_MOTOR_ADRESI = 'http://localhost:8000';

// E2E derlemesi (test izinleri ve test iletisi) asla mağaza paketi olamaz.
if (process.env.WXT_E2E === '1' && process.argv.some((arg) => arg === 'zip')) {
  throw new Error('WXT_E2E=1 ile paket (zip) üretilemez.');
}

export default defineConfig({
  modules: ['@wxt-dev/module-react'],
  ...(process.env.WXT_E2E === '1' ? { outDir: '.output-e2e' } : {}),
  manifest: (): UserManifest => {
    const e2eModu = process.env.WXT_E2E === '1';
    const acikAnahtar = process.env.WXT_EXTENSION_PUBLIC_KEY?.trim();

    const manifest: UserManifest = {
      name: 'Hirelign',
      description: "Açtığın iş ilanının CV'nle uyumunu gösterir.",
      permissions: ['activeTab', 'storage', 'sidePanel', 'scripting'],
      optional_host_permissions: [
        'https://*.indeed.com/*',
        'https://*.kariyer.net/*',
        'https://*.linkedin.com/*',
        'https://*.youthall.com/*',
      ],
      side_panel: {
        default_path: 'sidepanel.html',
      },
      action: {
        default_title: 'Hirelign: uyumu gör',
      },
    };

    if (e2eModu) {
      manifest.host_permissions = [
        'http://127.0.0.1/*',
        'http://www.kariyer.net/*',
        'https://www.kariyer.net/*',
        // F4-T9 (E105): kendiliğinden mod için Kariyer.net site izni; yalnız E2E derlemesi.
        'https://*.kariyer.net/*',
      ];
    }

    if (acikAnahtar) {
      manifest.key = acikAnahtar;
    }

    return manifest;
  },
  vite: () => {
    const motorAdresi =
      process.env.WXT_ENGINE_URL?.trim() || VARSAYILAN_MOTOR_ADRESI;
    const e2eDegeri = process.env.WXT_E2E === '1' ? '1' : '';

    return {
      define: {
        'import.meta.env.WXT_ENGINE_URL': JSON.stringify(motorAdresi),
        'import.meta.env.WXT_E2E': JSON.stringify(e2eDegeri),
      },
    };
  },
});
