import { describe, expect, it } from 'vitest';
import { guvenilirGonderen, mesajiIsle } from '../../entrypoints/background';

const ID = 'eklenti-kimligi';

describe('arka plan mesaj dinleyicisi', () => {
  it('eklentinin kendi sayfasından gelen mesajı kabul eder', () => {
    expect(guvenilirGonderen({ id: ID }, ID)).toBe(true);
    expect(mesajiIsle({ tur: 'deneme' }, { id: ID }, ID)).toEqual({
      ok: false,
      kod: 'desteklenmeyen_mesaj',
    });
  });

  it('başka eklentiden gelen mesajı reddeder', () => {
    expect(mesajiIsle({ tur: 'deneme' }, { id: 'baska' }, ID)).toBeNull();
  });

  it('bir sekmedeki içerik betiğinden gelen mesajı panel mesajı saymaz', () => {
    const sekme = { id: 1 } as chrome.tabs.Tab;
    expect(mesajiIsle({ tur: 'deneme' }, { id: ID, tab: sekme }, ID)).toBeNull();
  });

  it('şemaya uymayan mesajı reddeder', () => {
    expect(mesajiIsle({ baska: 1 }, { id: ID }, ID)).toBeNull();
  });
});
