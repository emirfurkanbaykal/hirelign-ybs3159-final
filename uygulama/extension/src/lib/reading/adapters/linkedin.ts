import { type JobAdapter, readAdapterSelectors } from './index';

export const linkedinAdapter: JobAdapter = {
  name: 'linkedin',
  domains: ['linkedin.com'],
  read(doc) {
    return (
      readAdapterSelectors(doc, {
        title: '.job-details-jobs-unified-top-card__job-title',
        company: '.job-details-jobs-unified-top-card__company-name',
        body: ['.jobs-description__content', '#job-details'],
      }) ??
      // Oturum açılmamış ziyaretçinin gördüğü sayfa ayrı sınıflar kullanır; Readability orada
      // ilan metni yerine "Similar jobs" listesini seçiyor.
      readAdapterSelectors(doc, {
        title: '.top-card-layout__title',
        company: '.topcard__org-name-link',
        body: '.show-more-less-html__markup',
      })
    );
  },
};
