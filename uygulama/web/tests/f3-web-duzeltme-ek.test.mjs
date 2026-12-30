// The lists show their own error line; only a lost session goes through fail() (AC-48).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

test("loadRecord: a failed list is no second general error", () => {
  const app = readFileSync(new URL("../js/app.js", import.meta.url), "utf8");
  const body = app.slice(app.indexOf("async function loadRecord()"), app.indexOf("function refreshLists"));
  assert.match(body, /state\.listStatus = "error"/);
  assert.match(body, /if \(e instanceof ApiError && e\.key === "errSession"\) return fail\(e\);/);
  assert.equal(body.match(/fail\(e\)/g).length, 1);
});
