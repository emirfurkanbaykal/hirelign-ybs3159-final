// K-K3-4 = A (E133): "İşler" sayfası ilanı listeden kimliğiyle çıkarır, adresi istek satırına yazmaz.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as jobsUi from "../js/jobs.js";
import { createApi } from "../js/api.js";

const read = (name) => readFileSync(new URL(`../js/${name}`, import.meta.url), "utf8");
const saved = { jobs: [{ id: "00000000000000aa", url: "https://ilan.example.com/1" }, { id: "00000000000000bb", url: "https://ilan.example.com/2/" }] };

test("kayıtlı ilanın kimliği adresle bulunur; yoksa null", () => {
  assert.equal(jobsUi.savedId(saved, "https://ilan.example.com/1#basvuru"), "00000000000000aa");
  assert.equal(jobsUi.savedId(saved, "https://ilan.example.com/2"), "00000000000000bb");
  assert.equal(jobsUi.savedId(saved, "https://ilan.example.com/3"), null);
  assert.equal(jobsUi.savedId(null, "https://ilan.example.com/1"), null);
});

test("web, ilan adresini hiçbir istek adresine koymaz", () => {
  assert.doesNotMatch(read("api.js"), /[?&]url=/);
  assert.doesNotMatch(read("app.js"), /unmarkJob\(url\)/);
});

test("biten kota 'meşgul' diye değil, açıkça söylenir", async () => {
  const real = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ error: "x", code: "quota_exceeded" }), { status: 429 });
  try { await assert.rejects(createApi(() => "t").findJobs({}), (e) => e.key === "errQuota"); } finally { globalThis.fetch = real; }
  assert.equal((read("i18n.js").match(/errQuota: "/g) || []).length, 2);
});
