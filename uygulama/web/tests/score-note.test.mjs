// K3-16 (E113, K-K3-3 A): skor gösteren her ekranda "Uyum skoru işe alınma şansı değildir." cümlesi.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { translate } from "../js/i18n.js";
import * as jobsUi from "../js/jobs.js";

const src = readFileSync(new URL("../js/app.js", import.meta.url), "utf8");
const body = (name) => {
  const start = src.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `${name} bulunamadı`);
  const next = src.indexOf("\nfunction ", start + 10);
  return src.slice(start, next < 0 ? undefined : next);
};

test("scoreNote metni jobs.js ile birebir aynı (TR ve EN)", () => {
  assert.equal(translate("tr", "scoreNote"), "Uyum skoru işe alınma şansı değildir.");
  assert.equal(translate("tr", "scoreNote"), jobsUi.TEXT.scoreNote[1]);
  assert.equal(translate("en", "scoreNote"), jobsUi.TEXT.scoreNote[0]);
});

for (const name of ["alertCard"]) {
  test(`${name} skor notunu gösterir`, () => {
    assert.ok(body(name).includes('t("scoreNote")'), `${name} içinde t("scoreNote") yok`);
  });
}
