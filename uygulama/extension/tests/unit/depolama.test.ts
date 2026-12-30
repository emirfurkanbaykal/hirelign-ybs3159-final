import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  getOturumAnahtari,
  setOturumAnahtari,
  temizle,
} from '../../src/lib/depolama';

interface MockStorageArea {
  get: ReturnType<typeof vi.fn>;
  set: ReturnType<typeof vi.fn>;
  remove: ReturnType<typeof vi.fn>;
  clear: ReturnType<typeof vi.fn>;
}

describe('depolama (oturum anahtarı)', () => {
  let sessionStore: Record<string, unknown>;
  let sessionMock: MockStorageArea;
  let localMock: MockStorageArea;

  beforeEach(() => {
    sessionStore = {};

    sessionMock = {
      get: vi.fn(
        async (
          keys?: string | string[] | Record<string, unknown> | null,
        ): Promise<Record<string, unknown>> => {
          if (typeof keys === 'string') {
            return keys in sessionStore ? { [keys]: sessionStore[keys] } : {};
          }
          if (Array.isArray(keys)) {
            const sonuc: Record<string, unknown> = {};
            for (const key of keys) {
              if (key in sessionStore) {
                sonuc[key] = sessionStore[key];
              }
            }
            return sonuc;
          }
          if (keys && typeof keys === 'object') {
            const sonuc: Record<string, unknown> = { ...keys };
            for (const key of Object.keys(keys)) {
              if (key in sessionStore) {
                sonuc[key] = sessionStore[key];
              }
            }
            return sonuc;
          }
          return { ...sessionStore };
        },
      ),
      set: vi.fn(async (items: Record<string, unknown>): Promise<void> => {
        Object.assign(sessionStore, items);
      }),
      remove: vi.fn(async (keys: string | string[]): Promise<void> => {
        const liste = Array.isArray(keys) ? keys : [keys];
        for (const key of liste) {
          delete sessionStore[key];
        }
      }),
      clear: vi.fn(async (): Promise<void> => {
        sessionStore = {};
      }),
    };

    localMock = {
      get: vi.fn(async () => ({})),
      set: vi.fn(async () => undefined),
      remove: vi.fn(async () => undefined),
      clear: vi.fn(async () => undefined),
    };

    vi.stubGlobal('chrome', {
      storage: {
        session: sessionMock,
        local: localMock,
      },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('oturum anahtarı tanımlı değilken null döner', async () => {
    const anahtar = await getOturumAnahtari();

    expect(anahtar).toBeNull();
    expect(sessionMock.get).toHaveBeenCalledTimes(1);
  });

  it('setOturumAnahtari ile kaydedilen anahtarı getOturumAnahtari ile okur', async () => {
    await setOturumAnahtari('ornek-oturum-123');
    const okunan = await getOturumAnahtari();

    expect(okunan).toBe('ornek-oturum-123');
    expect(sessionMock.set).toHaveBeenCalledTimes(1);
    expect(sessionMock.get).toHaveBeenCalledTimes(1);
  });

  it('temizle çağrısı oturum anahtarını session storage içinden siler', async () => {
    await setOturumAnahtari('ornek-oturum-123');
    await temizle();
    const okunan = await getOturumAnahtari();

    expect(okunan).toBeNull();
    expect(sessionMock.remove).toHaveBeenCalledTimes(1);
  });

  it('boş oturum anahtarını reddeder', async () => {
    await expect(setOturumAnahtari('   ')).rejects.toThrow();
    expect(sessionMock.set).not.toHaveBeenCalled();
  });

  it('chrome.storage.local hiçbir işlemde çağrılmaz', async () => {
    await setOturumAnahtari('ornek-oturum-123');
    await getOturumAnahtari();
    await temizle();

    expect(localMock.get).not.toHaveBeenCalled();
    expect(localMock.set).not.toHaveBeenCalled();
    expect(localMock.remove).not.toHaveBeenCalled();
    expect(localMock.clear).not.toHaveBeenCalled();
  });
});
