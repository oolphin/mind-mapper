import assert from "node:assert/strict";
import { test } from "node:test";
import {
  EMPTY_FILTER, filterPortfolio, formatMoney, isPortfolioFilter, meterPct, minutesToHours, parseAmount, parseHours,
  type PortfolioRow, portfolioTotals, sortPortfolio,
} from "../src/costs.ts";

test("montants saisis à la française ou à l'anglaise", () => {
  assert.equal(parseAmount("1 234,50"), 1234.5);
  assert.equal(parseAmount("1234.5"), 1234.5);
  assert.equal(parseAmount("1,234.50"), 1234.5);
  assert.equal(parseAmount("1.234,50 €"), 1234.5);
  assert.equal(parseAmount("2 000 000"), 2000000);
  assert.equal(parseAmount("12,5"), 12.5);
  assert.equal(parseAmount(""), null);
  assert.equal(parseAmount("  "), null);
  for (const bad of ["-5", "abc", "1,2,3.4.5", "12e3"]) assert.equal(parseAmount(bad), undefined, bad);
});

test("heures saisies en minutes", () => {
  assert.equal(parseHours("1,5"), 90);
  assert.equal(parseHours("2h30"), 150);
  assert.equal(parseHours("2 h"), 120);
  assert.equal(parseHours("90 min"), 90);
  assert.equal(parseHours(""), null);
  assert.equal(parseHours("bientôt"), undefined);
  assert.equal(minutesToHours(90), "1.5");
  assert.equal(minutesToHours(120), "2");
  assert.equal(minutesToHours(null), "");
});

test("format des montants selon la devise", () => {
  assert.match(formatMoney(1234.5, "EUR", "fr"), /1\s234,50\s€/);
  assert.equal(formatMoney(1234.5, "EUR", "en"), "€1,234.50");
  assert.ok(!formatMoney(150000, "XOF", "fr").includes(","), "pas de centimes en franc CFA");
  assert.equal(formatMoney(null, "EUR"), "—");
  assert.equal(meterPct(140), 100);
  assert.equal(meterPct(null), 0);
});

const row = (p: Partial<PortfolioRow>): PortfolioRow => ({
  id: p.code ?? "x", code: "X", title: "", kind: "mixte", color: null, state: "a_faire", pct: 0, window_start: null, window_end: null,
  tasks: 0, done: 0, late: 0, blocked: 0, next_due: null, teams: [], leads: [], health: "vert", reasons: [], costs: null, ...p,
});

test("portefeuille : filtres, tri par santé, totaux", () => {
  const rows = [
    row({ code: "A", health: "vert", pct: 80, teams: [{ id: "t1", name: "Réseau", color: null }] }),
    row({ code: "B", health: "rouge", pct: 10, leads: ["Awa Diop"] }),
    row({ code: "C", health: "termine", pct: 100, costs: { budget: 1000, planned: 900, actual: 950, forecast: 950, consumed_pct: 95, state: "attention" } }),
    row({ code: "D", health: "orange", pct: 40, window_end: "2026-12-20T00:00:00Z" }),
  ];
  assert.deepEqual(sortPortfolio(rows, "health").map((r) => r.code), ["B", "D", "A", "C"]);
  assert.deepEqual(filterPortfolio(rows, { ...EMPTY_FILTER, team: "t1" }).map((r) => r.code), ["A"]);
  assert.deepEqual(filterPortfolio(rows, { ...EMPTY_FILTER, team: "-" }).map((r) => r.code), ["B", "C", "D"]);
  assert.deepEqual(filterPortfolio(rows, { ...EMPTY_FILTER, text: "awa" }).map((r) => r.code), ["B"]);
  assert.deepEqual(filterPortfolio(rows, { ...EMPTY_FILTER, hideDone: true }).map((r) => r.code), ["A", "B", "D"]);
  const tot = portfolioTotals(rows);
  assert.equal(tot.count, 4);
  assert.equal(tot.by.rouge, 1);
  assert.equal(tot.pct, 58);
  assert.equal(tot.budget, 1000);
  assert.equal(tot.withCosts, 1);
  assert.ok(isPortfolioFilter(EMPTY_FILTER));
  assert.ok(!isPortfolioFilter({ ...EMPTY_FILTER, health: "violet" }));
});
