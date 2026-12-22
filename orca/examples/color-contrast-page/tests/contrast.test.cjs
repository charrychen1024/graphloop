"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..");
const contrast = require(path.join(ROOT, "contrast.js"));

const CLOSE = 1e-12;

function assertNear(actual, expected, label) {
  assert.ok(
    Math.abs(actual - expected) < CLOSE,
    `${label}: expected ${expected}, got ${actual}`
  );
}

test("black on white is 21.00 and all four levels pass", () => {
  const result = contrast.evaluate("#000000", "#ffffff");
  assert.equal(result.ratio, 21);
  assert.equal(result.ratio.toFixed(2), "21.00");
  assert.equal(result.aaNormal, true);
  assert.equal(result.aaLarge, true);
  assert.equal(result.aaaNormal, true);
  assert.equal(result.aaaLarge, true);
});

test("gray 777 on white is 4.48 with AA normal FAIL and AA large PASS", () => {
  const result = contrast.evaluate("#777777", "#ffffff");
  assertNear(result.ratio, 4.478089453577214, "unrounded ratio");
  assert.equal(result.ratio.toFixed(2), "4.48");
  assert.equal(result.aaNormal, false);
  assert.equal(result.aaLarge, true);
  assert.equal(result.aaaNormal, false);
  assert.equal(result.aaaLarge, false);
});

test("identical colors are 1.00 and all levels fail", () => {
  const result = contrast.evaluate("#123456", "#123456");
  assert.equal(result.ratio, 1);
  assert.equal(result.ratio.toFixed(2), "1.00");
  assert.equal(result.aaNormal, false);
  assert.equal(result.aaLarge, false);
  assert.equal(result.aaaNormal, false);
  assert.equal(result.aaaLarge, false);
});

test("invalid hex returns null from parseHex and evaluate throws TypeError", () => {
  const invalidValues = [
    "#12",
    "#1234",
    "#12345",
    "#1234567",
    "#GGGGGG",
    "fff",
    "",
    " #fff",
    "#fff ",
    "#ff0000ff",
    null
  ];
  for (const value of invalidValues) {
    assert.equal(contrast.parseHex(value), null, `parseHex(${JSON.stringify(value)})`);
  }
  assert.throws(() => contrast.evaluate("#12", "#ffffff"), TypeError);
  assert.throws(() => contrast.evaluate("#ffffff", "fff"), TypeError);
  assert.throws(() => contrast.contrastRatio("#GGGGGG", "#ffffff"), TypeError);
  assert.throws(
    () => contrast.contrastRatio("#ffffff", "#1234567"),
    (error) => error instanceof TypeError && /invalid color/.test(error.message)
  );
});

test("short hex and mixed case are equivalent", () => {
  assert.deepEqual(contrast.parseHex("#ABC"), contrast.parseHex("#aabbcc"));
  assert.equal(
    contrast.contrastRatio("#fff", "#000"),
    contrast.contrastRatio("#ffffff", "#000000")
  );
  assert.equal(
    contrast.contrastRatio("#ABC", "#FFF"),
    contrast.contrastRatio("#aabbcc", "#ffffff")
  );
});

test("ratio is symmetric and matches WCAG reference vectors", () => {
  const pairs = [
    ["#777777", "#ffffff"],
    ["#006ffb", "#ffffff"],
    ["#123456", "#abcdef"]
  ];
  for (const [foreground, background] of pairs) {
    assert.equal(
      contrast.contrastRatio(foreground, background),
      contrast.contrastRatio(background, foreground),
      `symmetry for ${foreground}/${background}`
    );
  }
  assertNear(contrast.contrastRatio("#ff0000", "#ffffff"), 3.998476770753999, "red on white");
  assertNear(contrast.contrastRatio("#0000ff", "#ffffff"), 8.592471358428805, "blue on white");
  assertNear(contrast.contrastRatio("#767676", "#ffffff"), 4.542224959605253, "767676 on white");
  assertNear(contrast.contrastRatio("#595959", "#ffffff"), 7.004729208035935, "595959 on white");
});

test("display rounding does not change threshold decisions", () => {
  const result = contrast.evaluate("#006ffb", "#ffffff");
  assertNear(result.ratio, 4.499888087779618, "unrounded ratio");
  assert.equal(result.ratio.toFixed(2), "4.50");
  assert.equal(result.aaNormal, false);
  assert.equal(result.aaLarge, true);
  assert.equal(result.aaaNormal, false);
  assert.equal(result.aaaLarge, false);
});

test("index.html contains two color inputs and a preview area", () => {
  const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
  const colorInputs = html.match(/<input\b[^>]*type="color"[^>]*>/gi) || [];
  assert.equal(colorInputs.length, 2);
  for (const id of [
    "fg-color",
    "bg-color",
    "preview",
    "preview-text",
    "ratio",
    "aa-normal",
    "aa-large",
    "aaa-normal",
    "aaa-large"
  ]) {
    assert.ok(html.includes(`id="${id}"`), `missing #${id}`);
  }
  assert.match(html, /value="#ffffff"/i);
  assert.match(html, /value="#000000"/i);
  assert.match(html, /<label[^>]*for="fg-color"[^>]*>[^<]*前景色/);
  assert.match(html, /<label[^>]*for="bg-color"[^>]*>[^<]*背景色/);
});

test("page loads local contrast.js only and makes no network requests", () => {
  const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
  const script = fs.readFileSync(path.join(ROOT, "contrast.js"), "utf8");
  const srcs = [...html.matchAll(/<script\b[^>]*src="([^"]+)"/g)].map((match) => match[1]);
  assert.deepEqual(srcs, ["contrast.js"]);
  for (const source of [html, script]) {
    assert.ok(!/https?:\/\//.test(source), "external URL found");
    assert.ok(!/\bfetch\s*\(/.test(source), "network API found");
    assert.ok(!/XMLHttpRequest/.test(source), "network API found");
    assert.ok(!/WebSocket/.test(source), "network API found");
    assert.ok(!/importScripts/.test(source), "network API found");
  }
});

test("README documents how to open and verify the page", () => {
  const readme = fs.readFileSync(path.join(ROOT, "README.md"), "utf8");
  const needles = [
    "open examples/color-contrast-page/index.html",
    "node --test examples/color-contrast-page/tests/contrast.test.cjs",
    "node --test examples/color-contrast-page/tests/browser.test.cjs",
    "CHROME_BIN",
    "21.00",
    "4.48",
    "#000000",
    "#ffffff",
    "#777777"
  ];
  for (const needle of needles) {
    assert.ok(readme.includes(needle), `README missing: ${needle}`);
  }
});