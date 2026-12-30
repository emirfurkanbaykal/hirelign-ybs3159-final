import { type JobAdapter, readAdapterSelectors } from './index';

export const kariyernetAdapter: JobAdapter = {
  name: 'kariyernet',
  domains: ['kariyer.net'],
  read(doc) {
    return readAdapterSelectors(doc, {
      title: '.job-title',
      company: '.company-name',
      body: '.job-detail-content',
    });
  },
};
