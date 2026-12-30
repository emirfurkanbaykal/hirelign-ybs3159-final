import test from "node:test";
import assert from "node:assert/strict";
import { blankBoxes, setBox, canContinue, acceptBoxes } from "../js/consent.js";
import { translate } from "../js/i18n.js";

test("kutu durumu saklanır, yalnızca (a) ve (b) düğmeyi açar, gerçek değerler gider", () => {
  let b = blankBoxes();
  assert.deepEqual(b, { main: false, abroad: false, marketing: false });
  assert.equal(canContinue(b), false);
  b = setBox(b, "main", true);
  assert.equal(canContinue(b), false);
  b = setBox(b, "marketing", true);
  assert.equal(canContinue(b), false);
  b = setBox(b, "abroad", true);
  assert.equal(canContinue(b), true);
  assert.deepEqual(acceptBoxes(b), { explicitConsent: true, abroadTransfer: true, marketingOptIn: true });
  b = setBox(b, "main", false);
  assert.equal(canContinue(b), false);
});

test("W1 düğmesi 'Devam et'", () => {
  assert.equal(translate("tr", "consentBtn"), "Devam et");
});
