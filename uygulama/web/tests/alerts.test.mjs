import test from "node:test";
import assert from "node:assert/strict";
import { hoursLimit, hourLabel, isNight, toggleHour, formHours, alertBody, hoursText } from "../js/alerts.js";

test("the plan sets how many hours a person may choose; the server's number wins", () => {
  assert.equal(hoursLimit("free"), 3);
  assert.equal(hoursLimit(null), 3);
  assert.equal(hoursLimit("pro"), 5);
  assert.equal(hoursLimit("free", 4), 4);
  assert.equal(hoursLimit("free", 0), 3);
});

test("hours are written as 00:00 to 23:00 and the night is 00:00 to 05:00", () => {
  assert.equal(hourLabel(3), "03:00");
  assert.equal(hourLabel(17), "17:00");
  assert.equal(isNight(2), true);
  assert.equal(isNight(6), false);
});

test("an hour is added while there is room, taken off by a second click, and stays sorted", () => {
  assert.deepEqual(toggleHour([], 4, 3), [4]);
  assert.deepEqual(toggleHour([4], 2, 3), [2, 4]);
  assert.deepEqual(toggleHour([2, 4], 3, 3), [2, 3, 4]);
  assert.deepEqual(toggleHour([2, 3, 4], 5, 3), [2, 3, 4]); // the fourth is refused
  assert.deepEqual(toggleHour([2, 3, 4], 3, 3), [2, 4]);
});

test("a form starts with the hours of the alert, or with 03:00", () => {
  assert.deepEqual(formHours(null), [3]);
  assert.deepEqual(formHours({ settings: { hours: [] } }), [3]);
  assert.deepEqual(formHours({ settings: { hours: [22, 2] } }), [2, 22]);
});

test("the body keeps hours to 0-23, once each, cut to the limit, and never empty", () => {
  const form = { focus: " veri ", location: "", min: "70", mail: true, hours: [5, 2, 2, 30, -1, 4, 3] };
  assert.deepEqual(alertBody(form, true, 3), { focus: "veri", location: null, min_score: 70, enabled: true, email_consent: true, hours: [2, 3, 4] });
  assert.deepEqual(alertBody({ ...form, hours: [] }, false, 3).hours, [3]);
  assert.equal(alertBody({ ...form, min: "500" }, true, 3).min_score, 100);
});

test("the chosen hours read as a short list", () => {
  assert.equal(hoursText([4, 2]), "02:00, 04:00");
});
