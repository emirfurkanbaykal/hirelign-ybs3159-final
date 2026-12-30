import { read } from '../src/lib/reading/read';

export default defineUnlistedScript(() => {
  return read(document, window.location.href);
});
