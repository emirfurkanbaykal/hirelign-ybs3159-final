import { z } from 'zod';

// İçerik betiğinden arka plana giden yalnız iki ileti (E98). Adres, başlık, metin yok.
export const IlanSayfasiIletisiSemasi = z.object({ tur: z.literal('ilan_sayfasi'), ilan: z.boolean() }).strict();
export const UyumuGorIletisiSemasi = z.object({ tur: z.literal('uyumu_gor') }).strict();

export const IcerikIletisiSemasi = z.union([IlanSayfasiIletisiSemasi, UyumuGorIletisiSemasi]);
export type IcerikIletisi = z.infer<typeof IcerikIletisiSemasi>;
