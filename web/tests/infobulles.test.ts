import assert from "node:assert/strict";
import { test } from "node:test";
import { placeNear } from "../src/placement.ts";

const view = { width: 1280, height: 800 };
const btn = (left: number, top: number, w = 32, h = 32) => ({ left, top, right: left + w, bottom: top + h });

test("aide alignée à droite d'un bouton collé au bord gauche : ramenée dans l'écran", () => {
  // Le cas de la capture : bouton d'aide à 230 px du bord, fenêtre de 440 px alignée sur sa droite.
  const p = placeNear(btn(230, 100), { width: 440, height: 220 }, view, "end");
  assert.equal(p.left, 8);
  assert.equal(p.side, "below");
  assert.equal(p.top, 136);
});

test("bouton au bord droit : la fenêtre ne dépasse pas à droite", () => {
  const p = placeNear(btn(1260, 100), { width: 300, height: 100 }, view);
  assert.equal(p.left + 300, view.width - 8);
});

test("pas de place en bas : la fenêtre passe au-dessus", () => {
  const p = placeNear(btn(400, 740), { width: 200, height: 300 }, view);
  assert.equal(p.side, "above");
  assert.equal(p.top, 740 - 4 - 300);
});

test("trop haute des deux côtés : côté le plus grand, hauteur bornée", () => {
  const p = placeNear(btn(400, 300), { width: 200, height: 2000 }, view);
  assert.equal(p.side, "below");
  assert.equal(p.maxHeight, 800 - 8 - 336);
  const q = placeNear(btn(400, 600), { width: 200, height: 2000 }, view);
  assert.equal(q.side, "above");
  assert.equal(q.top, 8);
  assert.equal(q.maxHeight, 600 - 4 - 8);
});

test("écran plus étroit que la fenêtre : collée à la marge gauche", () => {
  const p = placeNear(btn(100, 50), { width: 440, height: 100 }, { width: 360, height: 640 }, "end");
  assert.equal(p.left, 8);
  assert.equal(p.maxWidth, 344);
});
