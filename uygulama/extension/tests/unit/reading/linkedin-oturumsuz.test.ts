import { describe, expect, it } from 'vitest';
import { ilanSayfasiMi } from '../../../src/lib/otomatik/tanima';
import { kaliteKapisi } from '../../../src/lib/reading/quality';
import { read } from '../../../src/lib/reading/read';

// Oturum açılmamış LinkedIn ilan sayfası: sınıflar gerçek sayfadan, içerik kurgu.
const ADRES = 'https://www.linkedin.com/jobs/view/data-analyst-at-ornek-liman-4000000001/';

const benzerler = Array.from(
  { length: 25 },
  (_, i) => `<li><h3 class="base-search-card__title">Benzer Uzman ${i}</h3>
    <h4 class="base-search-card__subtitle">Kurgu Şirket ${i}</h4><span>İstanbul, Türkiye</span></li>`,
).join('');

const SAYFA = `<html><head><title>Data Analyst - Örnek Liman | LinkedIn</title></head><body>
  <h1 class="top-card-layout__title topcard__title">Data Analyst</h1>
  <a class="topcard__org-name-link topcard__flavor--black-link" href="#"> Örnek Liman A.Ş. </a>
  <div class="description__text description__text--rich"><section class="show-more-less-html">
    <div class="show-more-less-html__markup show-more-less-html__markup--clamp-after-5">
      <p>Örnek Liman operates fictional ports and builds reports for its teams in several regions.</p>
      <p><strong>Responsibilities:</strong></p>
      <ul><li>Collect and clean data from several departments</li><li>Prepare dashboards for managers</li></ul>
      <p><strong>What We’re Looking For:</strong></p>
      <ul><li>Bachelor’s degree in a relevant field</li><li>Advanced knowledge of MS Excel, Power BI and SQL</li>
      <li>Fluency in written and spoken English</li></ul>
    </div><button>Show more</button></section></div>
  <section><h2>Similar jobs</h2><ul>${benzerler}</ul></section></body></html>`;

function sayfa(html = SAYFA): Document {
  return new DOMParser().parseFromString(html, 'text/html');
}

describe('oturum açılmamış LinkedIn ilan sayfası', () => {
  it('ilan metnini okur, benzer ilanları okumaz ve kalite kapısından geçer', () => {
    const sonuc = read(sayfa(), ADRES);
    expect(sonuc.source).toBe('adapter');
    expect(sonuc.title).toBe('Data Analyst');
    expect(sonuc.company).toBe('Örnek Liman A.Ş.');
    expect(sonuc.text).toContain('Power BI and SQL');
    expect(sonuc.text).not.toContain('Benzer Uzman');
    expect(kaliteKapisi(sonuc.text).ok).toBe(true);
  });

  it('ilan sayfası olarak tanınır', () => {
    expect(ilanSayfasiMi(sayfa(), ADRES)).toBe(true);
  });
});

describe('İngilizce nitelik başlıkları', () => {
  const dolgu = 'Örnek Veri A.Ş. ekibine katılacak çalışma arkadaşı arıyoruz. '.repeat(8);

  it.each([
    'What We’re Looking For:',
    "WHAT WE'RE LOOKING FOR",
    'What we are looking for?',
    "Who we're looking for",
    '• Who You Are:',
    'About you',
    'What you bring',
    "What you'll bring:",
    'Your profile',
  ])('başlık satırı sayılır: %s', (baslik) => {
    expect(kaliteKapisi(`${dolgu}\n${baslik}\n- SQL\n${dolgu}`).ok).toBe(true);
  });

  it.each([
    'This is what we are looking for in every project we start.',
    'Who you are matters to us and to our customers.',
    'About your application: we will write to you soon',
    'Your profile will be deleted after six months.',
  ])('sıradan cümle başlık sayılmaz: %s', (cumle) => {
    const sonuc = kaliteKapisi(`${dolgu}\n${cumle}\n${dolgu}`);
    expect(sonuc.ok).toBe(false);
    if (!sonuc.ok) expect(sonuc.kod).toBe('no_requirements');
  });
});
