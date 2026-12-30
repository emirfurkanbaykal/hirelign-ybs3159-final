import test from "node:test";
import assert from "node:assert/strict";
import { claimsOf, nextStep, minutesLeft, sameAccount, RENEW_BEFORE_MS, WARN_BEFORE_MS } from "../js/session.js";

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const token = (claims) => `${b64({ alg: "HS256" })}.${b64(claims)}.signature`;
const NOW = Date.UTC(2026, 11, 10, 12, 0, 0);
const at = (ms, sub = "u1") => token({ sub, exp: Math.floor((NOW + ms) / 1000) });

test("the claims of a token are read without trusting it", () => {
  assert.deepEqual(claimsOf(at(60000)), { sub: "u1", exp: NOW + 60000 });
  for (const bad of [null, "", "x", "a.b.c", token({ sub: "u1" }), token({ exp: 1 })]) assert.equal(claimsOf(bad), null);
});

test("an active person is renewed quietly before the token expires", () => {
  assert.equal(nextStep(NOW, at(30 * 60000), NOW), "wait");
  assert.equal(nextStep(NOW, at(RENEW_BEFORE_MS - 1000), NOW - 60000), "renew");
});

test("an absent person is warned, then the session ends", () => {
  const away = NOW - 30 * 60000;
  assert.equal(nextStep(NOW, at(RENEW_BEFORE_MS - 1000), away), "wait");
  assert.equal(nextStep(NOW, at(WARN_BEFORE_MS - 1000), away), "warn");
  assert.equal(nextStep(NOW, at(-1000), NOW), "expired");
  assert.equal(nextStep(NOW, "broken", NOW), "expired");
});

test("the warning counts whole minutes and the work is kept only for the same account", () => {
  assert.equal(minutesLeft(NOW, at(90000)), 2);
  assert.equal(minutesLeft(NOW, at(5000)), 1);
  assert.equal(sameAccount(at(1000, "u1"), at(9000, "u1")), true);
  assert.equal(sameAccount(at(1000, "u1"), at(9000, "u2")), false);
  assert.equal(sameAccount(null, at(9000, "u1")), false);
});
