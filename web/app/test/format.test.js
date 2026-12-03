import { test } from "node:test";
import assert from "node:assert/strict";
import { ageText, sizeText, pctText, parseTs, toIso, agoText, durationText, compactNumber, levelInfo, stageLabel, worstLevel, stateFromThresholds } from "../lib/format.js";

test("ageText picks a compact unit", () => {
  assert.equal(ageText(0), "0 s");
  assert.equal(ageText(58), "58 s");
  assert.equal(ageText(120), "2 min");
  assert.equal(ageText(3 * 3600), "3 h");
  assert.equal(ageText(3 * 86400), "3 d");
  assert.equal(ageText(null), "sem dado");
  assert.equal(ageText(NaN), "sem dado");
  assert.equal(ageText(-1), "sem dado");
});

test("sizeText uses a decimal comma and 1024 base", () => {
  assert.equal(sizeText(0), "0 B");
  assert.equal(sizeText(1023), "1023 B");
  assert.equal(sizeText(1536), "1,50 KB");
  assert.equal(sizeText(10 * 1024 * 1024), "10,0 MB");
  assert.equal(sizeText(3.5 * 1024 ** 3), "3,50 GB");
  assert.equal(sizeText(undefined), "sem dado");
});

test("pctText rounds to one decimal", () => {
  assert.equal(pctText(41), "41%");
  assert.equal(pctText(3.14159), "3,1%");
  assert.equal(pctText(null), "sem dado");
});

test("parseTs reads ISO and SQLite UTC timestamps", () => {
  assert.equal(parseTs("2026-12-01 23:16:53"), Date.parse("2026-12-01T23:16:53Z"));
  assert.equal(parseTs("2026-12-03T14:39:50Z"), Date.parse("2026-12-03T14:39:50Z"));
  assert.equal(parseTs("lixo"), null);
  assert.equal(parseTs(null), null);
  assert.equal(toIso("2026-12-01 23:16:53"), "2026-12-01T23:16:53.000Z");
  assert.equal(toIso(""), null);
});

test("agoText and durationText", () => {
  const now = Date.parse("2026-12-03T12:00:00Z");
  assert.equal(agoText("2026-12-03T09:00:00Z", now), "há 3 h");
  assert.equal(agoText(null, now), "sem dado");
  assert.equal(durationText("2026-12-03T14:41:16Z", "2026-12-03T14:42:04Z"), "48 s");
  assert.equal(durationText("2026-12-03T14:41:16Z", null), "");
});

test("compactNumber", () => {
  assert.equal(compactNumber(53), "53");
  assert.equal(compactNumber(359846), "360 mil");
  assert.equal(compactNumber(1500000), "1,5 mi");
  assert.equal(compactNumber(2000000), "2 mi");
  assert.equal(compactNumber(null), "sem dado");
});

test("levelInfo maps RAG levels and treats anything else as unknown", () => {
  assert.deepEqual(levelInfo("green"), { tone: "ok", word: "ok", meter: "ok" });
  assert.equal(levelInfo("red").tone, "fail");
  assert.equal(levelInfo("yellow").word, "atenção");
  assert.equal(levelInfo("???").tone, "neutral");
  assert.equal(levelInfo(undefined).meter, null);
});

test("stageLabel and worstLevel", () => {
  assert.equal(stageLabel("producao"), "Produção");
  assert.equal(stageLabel(null), "sem estágio");
  assert.equal(worstLevel(["green", "yellow", "unknown"]), "yellow");
  assert.equal(worstLevel(["unknown"]), "unknown");
  assert.equal(worstLevel([]), "unknown");
  assert.equal(worstLevel(["green", "red"]), "red");
});

test("stateFromThresholds follows the server ruler, never fixed numbers", () => {
  const th = { enabled: true, warn_pct: 50, danger_pct: 85 };
  assert.equal(stateFromThresholds(49, th), "ok");
  assert.equal(stateFromThresholds(50, th), "warn");
  assert.equal(stateFromThresholds(85, th), "warn");
  assert.equal(stateFromThresholds(86, th), "fail");
  assert.equal(stateFromThresholds(60, { ...th, enabled: false }), null);
  assert.equal(stateFromThresholds(60, null), null);
  assert.equal(stateFromThresholds(null, th), null);
});
