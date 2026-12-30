import { type JobAdapter, readAdapterSelectors } from './index';

export const indeedAdapter: JobAdapter = {
  name: 'indeed',
  domains: ['indeed.com'],
  read(doc) {
    return readAdapterSelectors(doc, {
      title: '.jobsearch-JobInfoHeader-title',
      company: '[data-testid="inlineHeader-companyName"]',
      body: '#jobDescriptionText',
    });
  },
};
