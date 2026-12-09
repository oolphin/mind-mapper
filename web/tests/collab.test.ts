// Commentaires (mentions @, fichiers), rapports planifiés et agenda : logique sans écran.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  describe, feedUrls, fileProblem, fileSize, insertMention, mentionQuery, mentionsIn, parseEmails, splitMentions, suggest,
} from "../src/collab.ts";

const people = [
  { id: "1", name: "Camille Durand" },
  { id: "2", name: "Thomas Lefèvre" },
  { id: "3", name: "Élodie Martin" },
  { id: "4", name: "Camille" },
];

test("une mention commence par @ en début de texte ou après une espace", () => {
  assert.deepEqual(mentionQuery("Merci @Cam", 10), { start: 6, query: "Cam" });
  assert.deepEqual(mentionQuery("@", 1), { start: 0, query: "" });
  assert.equal(mentionQuery("ecrire a guy@lab.fr", 19), null);
  assert.equal(mentionQuery("pas de mention", 14), null);
  assert.equal(mentionQuery("@a\nb", 4), null);
});

test("suggestions sans accents ni casse, début de nom d'abord", () => {
  assert.deepEqual(suggest(people, "elo").map((p) => p.id), ["3"]);
  assert.deepEqual(suggest(people, "lef").map((p) => p.id), ["2"]);
  assert.deepEqual(suggest(people, "cam").map((p) => p.id), ["1", "4"]);
  assert.equal(suggest(people, "").length, 4);
});

test("insertion d'une mention au curseur", () => {
  const r = insertMention("Merci @Cam pour tout", 10, 6, people[0]);
  assert.equal(r.text, "Merci @Camille Durand pour tout");
  assert.equal(r.caret, 22);
});

test("seules les mentions restées dans le texte sont envoyées", () => {
  assert.deepEqual(mentionsIn("@Camille Durand et @Thomas Lefèvre, voyez", people).sort(), ["1", "2"]);
  // « @Camille Durand » ne vaut pas aussi pour « Camille »
  assert.deepEqual(mentionsIn("@Camille Durand", people), ["1"]);
  assert.deepEqual(mentionsIn("@Camille seule", people), ["4"]);
  assert.deepEqual(mentionsIn("@Camilles", people), []);
  assert.deepEqual(mentionsIn("Rien ici", people), []);
});

test("découpage pour l'affichage", () => {
  assert.deepEqual(splitMentions("Vu avec @Élodie Martin, ok", ["Élodie Martin"]), [
    { text: "Vu avec ", mention: false }, { text: "@Élodie Martin", mention: true }, { text: ", ok", mention: false },
  ]);
  assert.deepEqual(splitMentions("texte", []), [{ text: "texte", mention: false }]);
});

test("tailles et contrôle des fichiers avant envoi", () => {
  assert.equal(fileSize(512), "512 o");
  assert.equal(fileSize(3 * 1024 * 1024 + 400 * 1024), "3,4 Mo");
  assert.equal(fileSize(20 * 1024, "en"), "20 KB");
  const accept = [".png", ".pdf", ".cfg"];
  assert.equal(fileProblem({ name: "sw.CFG", size: 10 }, accept, 100), null);
  assert.equal(fileProblem({ name: "outil.exe", size: 10 }, accept, 100), "type");
  assert.equal(fileProblem({ name: "plan.pdf", size: 101 }, accept, 100), "size");
  assert.equal(fileProblem({ name: "vide.png", size: 0 }, accept, 100), "empty");
});

test("rythme d'envoi en clair", () => {
  const base = { weekday: 0, monthday: 1, hour: 8, minute: 0, workdays: true };
  assert.equal(describe({ ...base, frequency: "weekly" }, "fr"), "Chaque lundi à 08:00");
  assert.equal(describe({ ...base, frequency: "weekly", weekday: 4 }, "en"), "Every Friday at 08:00");
  assert.equal(describe({ ...base, frequency: "daily", minute: 30, hour: 7 }, "fr"), "Chaque jour ouvré à 07:30");
  assert.equal(describe({ ...base, frequency: "daily", workdays: false }, "en"), "Every day at 08:00");
  assert.equal(describe({ ...base, frequency: "monthly" }, "fr"), "Le 1er de chaque mois à 08:00");
  assert.equal(describe({ ...base, frequency: "monthly", monthday: 22 }, "en"), "On the 22nd of every month at 08:00");
});

test("adresses saisies en vrac", () => {
  assert.deepEqual(parseEmails("a@b.fr; c@d.com\nA@B.fr, pas-une-adresse"), { ok: ["a@b.fr", "c@d.com"], bad: ["pas-une-adresse"] });
});

test("adresses du flux d'agenda", () => {
  const u = feedUrls("/api/calendar/abc.ics", "https://mm.lan");
  assert.equal(u.https, "https://mm.lan/api/calendar/abc.ics");
  assert.equal(u.webcal, "webcal://mm.lan/api/calendar/abc.ics");
  assert.ok(u.google.startsWith("https://calendar.google.com/calendar/r?cid=webcal%3A%2F%2Fmm.lan"));
  assert.equal(feedUrls("/x.ics", "http://localhost:5173", "https://planning.exemple.fr/").https, "https://planning.exemple.fr/x.ics");
});
