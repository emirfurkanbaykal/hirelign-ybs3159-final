# Hirelign Chrome Eklentisi

WXT, React 18 ve TypeScript ile hazırlanmış Chrome MV3 eklenti iskeleti.

## Komutlar

Tüm komutları `extension/` klasörü içinden çalıştırın:

```bash
npm install          # Bağımlılıkları kurar ve WXT tiplerini hazırlar
npm run dev          # Geliştirme modunda eklentiyi başlatır
npm run build        # Üretim derlemesini (.output/) oluşturur
npm run zip          # Chrome Web Store için paket (.zip) üretir
npm run compile      # TypeScript tür denetimi (tsc --noEmit)
npm test             # Birim testlerini çalıştırır (Vitest)
npm run e2e          # Uçtan uca testleri çalıştırır (Playwright)
```
