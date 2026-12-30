import { z } from 'zod';

export const DesteklenmemeNedeniSemasi = z.enum([
  'non_http',
  'web_store',
  'invalid_url',
]);

export const OkunmusIcerikSemasi = z.object({
  source: z.enum(['selection', 'adapter', 'readability']),
  title: z.string().nullable(),
  company: z.string().nullable(),
  text: z.string(),
  domain: z.string(),
});

export const DesteklenmeyenReadResultSemasi = z.object({
  source: z.literal('unsupported'),
  title: z.null(),
  company: z.null(),
  text: z.literal(''),
  domain: z.literal('unknown'),
  reason: DesteklenmemeNedeniSemasi,
});

export const BosReadResultSemasi = z.object({
  source: z.literal('empty'),
  title: z.null(),
  company: z.null(),
  text: z.literal(''),
  domain: z.string(),
});

export const ReadResultSemasi = z.union([
  OkunmusIcerikSemasi,
  DesteklenmeyenReadResultSemasi,
  BosReadResultSemasi,
]);

export const OkumaKaydiSemasi = z.discriminatedUnion('durum', [
  z.object({
    durum: z.literal('hazir'),
    sekmeId: z.number().int().nonnegative(),
    /** Parçasız https ilan bağlantısı; yalnız bellekte, kayıt gövdesinde kullanılır (F3 AC-31). */
    baglanti: z.string().nullable().optional(),
    sonuc: ReadResultSemasi,
  }),
  z.object({
    durum: z.literal('desteklenmeyen_sayfa'),
    sekmeId: z.number().int().nonnegative(),
    neden: DesteklenmemeNedeniSemasi,
    sonuc: DesteklenmeyenReadResultSemasi,
  }),
  z.object({
    durum: z.literal('okuma_hatasi'),
    sekmeId: z.number().int().nonnegative(),
    kod: z.literal('okuma_basarisiz'),
  }),
]);

export type OkunmusIcerik = z.infer<typeof OkunmusIcerikSemasi>;
export type OkumaKaydi = z.infer<typeof OkumaKaydiSemasi>;

export const PANEL_PORT_ADI = 'hirelign-panel';

export const OkumaSonucunuAlMesajiSemasi = z.object({
  tur: z.literal('okuma_sonucunu_al'),
  sekmeId: z.number().int().nonnegative(),
});

export const YeniOkumaAlindiMesajiSemasi = z.object({
  tur: z.literal('yeni_okuma_alindi'),
  sekmeId: z.number().int().nonnegative(),
});

export const AnalizBittiMesajiSemasi = z.object({
  tur: z.literal('analiz_bitti'),
  sekmeId: z.number().int().nonnegative(),
});

/** Yalnız E2E derlemesinde çağrılır; fabrika olduğu için üretim paketinden atılır (AC-31). */
export function e2eTiklaMesajiSemasi() {
  return z.object({
    tur: z.literal('e2e_tikla'),
    sekmeId: z.number().int().nonnegative(),
  });
}

export const PaneldenArkaPlanaMesajSemasi = z.discriminatedUnion('tur', [
  OkumaSonucunuAlMesajiSemasi,
  YeniOkumaAlindiMesajiSemasi,
  AnalizBittiMesajiSemasi,
]);

export const YeniOkumaMesajiSemasi = z.object({
  tur: z.literal('yeni_okuma'),
  kayit: OkumaKaydiSemasi,
});

export const ArkaPlandanPaneleMesajSemasi = z.discriminatedUnion('tur', [
  YeniOkumaMesajiSemasi,
]);

export type PaneldenArkaPlanaMesaj = z.infer<
  typeof PaneldenArkaPlanaMesajSemasi
>;
export type ArkaPlandanPaneleMesaj = z.infer<
  typeof ArkaPlandanPaneleMesajSemasi
>;
