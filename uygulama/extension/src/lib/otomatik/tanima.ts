// İlan sayfası tanıma: yalnız adres + öğe varlığı. Metin okunmaz (F4-AC-16).
export const SITE_KIMLIKLERI = ['linkedin', 'kariyernet', 'youthall', 'indeed'] as const;
export type SiteKimligi = (typeof SITE_KIMLIKLERI)[number];

interface SiteTanimi {
  alan: string;
  ilanMi: (yol: string, sorgu: URLSearchParams) => boolean;
  isaretler: string[];
}

const SITELER: Record<SiteKimligi, SiteTanimi> = {
  linkedin: {
    alan: 'linkedin.com',
    ilanMi: (yol) => /^\/jobs\/view\/(?:[^/]*-)?\d+\/?$/.test(yol),
    isaretler: [
      '.job-details-jobs-unified-top-card__job-title',
      '.jobs-description__content',
      '#job-details',
      // Oturum açılmamış sayfa
      '.top-card-layout__title',
      '.show-more-less-html__markup',
    ],
  },
  kariyernet: {
    alan: 'kariyer.net',
    ilanMi: (yol) => /^\/is-ilani\/[^/]+/.test(yol),
    isaretler: ['.job-title', '.job-detail-content'],
  },
  youthall: {
    alan: 'youthall.com',
    ilanMi: (yol) => /^\/[^/]+\/[^/]+/.test(yol),
    isaretler: ['.yh-job-title', '.yh-job-description'],
  },
  indeed: {
    alan: 'indeed.com',
    ilanMi: (yol, sorgu) => yol === '/viewjob' && (sorgu.get('jk') ?? '') !== '',
    isaretler: ['.jobsearch-JobInfoHeader-title', '#jobDescriptionText'],
  },
};

function ayristir(adres: string): URL | null {
  try {
    const u = new URL(adres);
    return u.protocol === 'https:' ? u : null;
  } catch {
    return null;
  }
}

function siteBul(u: URL): SiteKimligi | null {
  const h = u.hostname.toLowerCase();
  for (const kimlik of SITE_KIMLIKLERI) {
    const alan = SITELER[kimlik].alan;
    if (h === alan || h.endsWith(`.${alan}`)) return kimlik;
  }
  return null;
}

export function adresinSitesi(adres: string): SiteKimligi | null {
  const u = ayristir(adres);
  return u ? siteBul(u) : null;
}

export function ilanAdresiSitesi(adres: string): SiteKimligi | null {
  const u = ayristir(adres);
  if (!u) return null;
  const site = siteBul(u);
  if (!site) return null;
  return SITELER[site].ilanMi(u.pathname, u.searchParams) ? site : null;
}

export function ilanSayfasiMi(doc: Document, adres: string): boolean {
  const site = ilanAdresiSitesi(adres);
  if (!site) return false;
  return SITELER[site].isaretler.some((s) => doc.querySelector(s) !== null);
}
