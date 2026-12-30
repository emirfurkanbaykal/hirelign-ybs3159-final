import { type JobAdapter, readAdapterSelectors } from './index';

export const youthallAdapter: JobAdapter = {
  name: 'youthall',
  domains: ['youthall.com'],
  read(doc) {
    return readAdapterSelectors(doc, {
      title: '.yh-job-title',
      company: '.yh-company-name',
      body: '.yh-job-description',
    });
  },
};
