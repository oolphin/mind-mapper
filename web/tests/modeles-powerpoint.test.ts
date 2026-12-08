import assert from "node:assert/strict";
import { test } from "node:test";
import type { CompanyTemplate } from "../src/api.ts";
import {
  fileProblem, humanSize, knownTemplate, layoutIndex, nameFromFile, templateIdOf, templateKey, templateSwatches,
} from "../src/companyTemplates.ts";

const ID = "3f2b8c1e-0a4d-4c7e-9b1a-2d5e6f708192";
const tpl = (p: Partial<CompanyTemplate> = {}): CompanyTemplate => ({
  id: ID, name: "Charte", filename: "charte.potx", size: 1000, has_thumbnail: false,
  cover_layout: null, content_layout: null, panel: false, updated_at: null,
  info: {
    width_in: 13.333, height_in: 7.5, ratio: "16:9", slides: 0, dark: false,
    layouts: [0, 1, 2, 3, 4, 5].map((index) => ({ index, name: `L${index}`, placeholders: [] })),
    colors: { dk2: "#12355b", lt2: "#e7e6e6", accent1: "#12355b", accent2: "#f26b1d", accent3: "pas une couleur" },
    fonts: { major: "Georgia", minor: "Verdana" }, cover: 0, content: 5,
  },
  ...p,
});

test("clé de choix d'un modèle et retour à l'identifiant", () => {
  assert.equal(templateKey(ID), `modele:${ID}`);
  assert.equal(templateIdOf(templateKey(ID)), ID);
  assert.equal(templateIdOf("nuit"), null);
  assert.equal(templateIdOf("modele:../../etc"), null);
  assert.equal(templateIdOf(null), null);
});

test("un modèle supprimé n'est plus reconnu", () => {
  assert.equal(knownTemplate(templateKey(ID), [tpl()])?.name, "Charte");
  assert.equal(knownTemplate(templateKey(ID), []), null);
  assert.equal(knownTemplate("classique", [tpl()]), null);
});

test("contrôle du fichier avant l'envoi", () => {
  assert.equal(fileProblem("charte.potx", 10), null);
  assert.equal(fileProblem("Charte.PPTX", 10), null);
  assert.match(fileProblem("charte.pptm", 10) ?? "", /macros/);
  assert.match(fileProblem("charte.potm", 10) ?? "", /macros/);
  assert.match(fileProblem("charte.odp", 10) ?? "", /\.potx/);
  assert.match(fileProblem("charte.potx", 0) ?? "", /vide/);
  assert.match(fileProblem("charte.potx", 21 * 1024 * 1024) ?? "", /20 Mo/);
});

test("nom proposé d'après le fichier", () => {
  assert.equal(nameFromFile("Charte_graphique-2027.potx"), "Charte graphique 2027");
  assert.equal(nameFromFile(".potx"), "Modèle");
  assert.equal(nameFromFile("ardent-reseaux.potx"), "Ardent reseaux");
});

test("disposition retenue : la choisie si elle existe, sinon la proposée", () => {
  assert.equal(layoutIndex(tpl(), "cover"), 0);
  assert.equal(layoutIndex(tpl(), "content"), 5);
  assert.equal(layoutIndex(tpl({ content_layout: 2 }), "content"), 2);
  assert.equal(layoutIndex(tpl({ content_layout: 40 }), "content"), 5);
});

test("couleurs du modèle et taille lisible", () => {
  assert.deepEqual(templateSwatches(tpl()), ["#12355b", "#e7e6e6", "#12355b", "#f26b1d"]);
  assert.deepEqual(humanSize(512), { n: "512", unit: "{n} o" });
  assert.deepEqual(humanSize(2048), { n: "2", unit: "{n} Ko" });
  assert.deepEqual(humanSize(3 * 1024 * 1024), { n: "3.0", unit: "{n} Mo" });
});
