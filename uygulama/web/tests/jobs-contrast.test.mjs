// The match label on a job card is small text (12px): it needs a contrast of 4.5 to 1 in both themes.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../css/app.css", import.meta.url), "utf8");
const block = (selector) => {
  const start = css.indexOf(`${selector} {`);
  assert.notEqual(start, -1, selector);
  return Object.fromEntries([...css.slice(start, css.indexOf("}", start)).matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]));
};
const color = (text) => (text.startsWith("#") ? [1, 3, 5].map((i) => parseInt(text.slice(i, i + 2), 16)) : text.match(/[\d.]+/g).map(Number));
const over = ([r, g, b, a = 1], base) => [r, g, b].map((v, i) => v * a + base[i] * (1 - a));
const light = (rgb) => rgb.map((v) => v / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => { const [x, y] = [light(a), light(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

const root = block(":root");
const themes = {
  light: { ...root, ...block(':root:not([data-theme="dark"]) .job-card') },
  dark: { ...root, ...block(':root[data-theme="dark"]') },
};
for (const [name, vars] of Object.entries(themes)) {
  test(`the match labels are readable on a card, ${name} theme`, () => {
    for (const base of ["--bg", "--bg2"]) for (const label of ["--ok", "--warn", "--bad", "--muted"]) {
      const ratio = contrast(color(vars[label]), over(color(vars["--card"]), color(vars[base])));
      assert.ok(ratio >= 4.5, `${label} on ${base}: ${ratio.toFixed(2)}`);
    }
  });
}
