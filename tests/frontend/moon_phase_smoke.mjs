
import assert from "node:assert/strict";
import { calculateMoonPhase } from "../../views/star-feather/feathers/moon-phase.mjs";
const full = calculateMoonPhase(new Date("2026-12-24T01:28:00Z"));
assert.equal(full.key, "full");
assert.ok(full.illuminationPercent > 99.8);
const firstQuarter = calculateMoonPhase(new Date("2026-12-17T05:42:00Z"));
assert.equal(firstQuarter.key, "first-quarter");
assert.ok(Math.abs(firstQuarter.illuminationPercent - 50) < 0.1);
const lastQuarter = calculateMoonPhase(new Date("2026-12-30T18:59:00Z"));
assert.equal(lastQuarter.key, "last-quarter");
assert.ok(Math.abs(lastQuarter.illuminationPercent - 50) < 0.1);
const nextMorning = calculateMoonPhase(new Date("2026-12-25T00:00:00Z"));
assert.equal(nextMorning.key, "waning-gibbous");
assert.equal(nextMorning.waxing, false);
assert.ok(nextMorning.illuminationPercent > 98);
const newMoon = calculateMoonPhase(new Date("2027-01-07T20:26:00Z"));
assert.equal(newMoon.key, "new");
assert.ok(newMoon.illuminationPercent < 0.1);
assert.notEqual(newMoon.path, full.path, "new and full Moon silhouettes must differ");
assert.match(newMoon.path, /^M 50 0 A 50 50/);
assert.match(full.path, /^M 50 0 A 50 50/);
console.log("moon phase smoke: passed", {
  full: full.illuminationPercent,
  firstQuarter: firstQuarter.illuminationPercent,
  lastQuarter: lastQuarter.illuminationPercent,
  waning: nextMorning.illuminationPercent,
  new: newMoon.illuminationPercent,
});
