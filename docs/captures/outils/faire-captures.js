// Refait toutes les captures du README à partir du jeu de démonstration.
// Mode d'emploi dans docs/captures/outils/LISEZMOI.md.
const path = require('path');
const os = require('os');
const { chromium } = require('playwright');
// Deuxième argument : clair (par défaut) ou sombre. Le mode « système » de l'application suit le navigateur.
const MODE = process.argv[3] === 'sombre' ? 'sombre' : 'clair';
const OUT = path.join(__dirname, '..', MODE) + path.sep;
require('fs').mkdirSync(OUT, { recursive: true });
const XLSX = path.join(os.tmpdir(), 'planning-renouvellement-postes.xlsx');
const PASS = 'Demo-Vitrine-2027!';
const PROJECT = 'NTE-DC27 · Déménagement du datacenter de Nantes';

async function session(b, email, opts = {}, clock = null) {
  const ctx = await b.newContext({ viewport: { width: 1600, height: 1000 }, locale: 'fr-FR', timezoneId: 'Europe/Paris', colorScheme: MODE === 'sombre' ? 'dark' : 'light', ...opts });
  const p = await ctx.newPage();
  // Les courbes de suivi dépendent de l'heure : on se place pendant la préparation du datacenter.
  if (clock) await p.clock.setFixedTime(new Date(clock));
  await p.goto('http://localhost:5173');
  await p.fill('input >> nth=0', email);
  await p.fill('input[type=password]', PASS);
  await p.keyboard.press('Enter');
  await p.waitForTimeout(1500);
  await p.selectOption('select[aria-label=Intervention]', { label: PROJECT });
  await p.waitForTimeout(800);
  // On arrive sur l'accueil : on passe sur la carte de l'intervention.
  await p.click('nav.tabs >> text=Mind map');
  await p.waitForTimeout(1200);
  return { ctx, p };
}

const tile = (p, t) => p.locator(`.react-flow__node:has-text("${t}")`).first();

async function zoomOn(p, t, steps) {
  const box = await tile(p, t).boundingBox();
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  for (let i = 0; i < steps; i++) { await p.mouse.wheel(0, -100); await p.waitForTimeout(120); }
  await p.waitForTimeout(500);
}

(async () => {
  const b = await chromium.launch({ args: ['--lang=fr-FR'] });
  const only = process.argv[2];

  if (!only || only === 'stills') {
    const { ctx, p } = await session(b, 'camille.durand@demo.fr');
    // 1. Carte avec une tâche ouverte : l'écran principal
    await tile(p, 'Préconfig. switchs cœur').click();
    await zoomOn(p, 'Plan de retour arrière', 4);
    await p.screenshot({ path: OUT + 'carte-et-checklist.png' });

    // 2. Carte entière, plein écran
    await p.click('[aria-label="Plein écran"]'); await p.waitForTimeout(600);
    await p.click('[aria-label="Carte seule"]'); await p.waitForTimeout(600);
    await p.click('.react-flow__controls-fitview'); await p.waitForTimeout(800);
    await p.screenshot({ path: OUT + 'carte-plein-ecran.png' });
    await p.keyboard.press('Escape'); await p.waitForTimeout(400);
    await p.click('[aria-label="Afficher le panneau"]').catch(() => {}); await p.waitForTimeout(400);

    // 3. Panneau en grand sur le Go / No go
    await tile(p, 'Go / No go').click(); await p.waitForTimeout(400);
    await p.click('[aria-label="Panneau en grand"]'); await p.waitForTimeout(800);
    await p.screenshot({ path: OUT + 'panneau-en-grand.png' });

    // 3 bis. Ce qui reste à faire par personne, et la carte filtrée sur la première
    await p.click('[aria-label="Revenir à la carte"]', { timeout: 2000 }).catch(() => {}); await p.waitForTimeout(500);
    await p.click('.progchip'); await p.waitForTimeout(500);
    await p.locator('.todo .who-name').first().click(); await p.waitForTimeout(300);
    await p.locator('.todo .people > li').first().locator('text=Sur la carte').click(); await p.waitForTimeout(1300);
    await p.screenshot({ path: OUT + 'a-faire-par-intervenant.png' });
    await p.click('.todo >> text=Fermer');
    await p.selectOption('.mapbar select', ''); await p.waitForTimeout(400);

    // 3 ter. Menu de statut sur une tuile, avec deux tuiles agrandies à côté
    await tile(p, 'Préconfig').locator('.grow').click();
    await tile(p, 'Nuit de bascule').locator('.grow').click(); await p.waitForTimeout(300);
    await tile(p, 'Migration des VM').locator('.stdot').click(); await p.waitForTimeout(400);
    {
      const r = await p.locator('.react-flow').boundingBox();
      await p.screenshot({ path: OUT + 'statut-et-tuile-agrandie.png', clip: { x: r.x + 230, y: r.y, width: 640, height: r.height } });
    }
    await p.keyboard.press('Escape');
    await tile(p, 'Préconfig').locator('.grow').click();
    await tile(p, 'Nuit de bascule').locator('.grow').click(); await p.waitForTimeout(300);

    // 3 quater. Les autres vues du même plan : liste, tableau par personne, calendrier, puis Mes tâches
    await p.click('.viewswitch [aria-label="Liste"]'); await p.waitForTimeout(900);
    // Un clic sur le nom le renomme : le détail s'ouvre par le bouton « Détails » de la ligne.
    await p.locator('.lrow:has-text("Préconfig. switchs cœur") .detailsbtn').click(); await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'vue-liste.png' });
    await p.locator('.lrow:has-text("Règles firewall") .c-personnes .cellbtn').click(); await p.waitForTimeout(400);
    await p.screenshot({ path: OUT + 'vue-liste-affecter.png' });
    await p.keyboard.press('Escape');
    await p.click('.lv-bar [aria-label="Grouper"]'); await p.waitForTimeout(300);
    await p.locator('.popover [role=radio]:has-text("Personne")').click(); await p.waitForTimeout(600);
    await p.click('[aria-label="Carte seule"]'); await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'vue-liste-par-personne.png' });
    await p.click('[aria-label="Afficher le panneau"]'); await p.waitForTimeout(300);
    await p.click('.lv-bar [aria-label^="Grouper"]'); await p.waitForTimeout(300);
    await p.locator('.popover [role=radio]:has-text("Phase")').click(); await p.waitForTimeout(300);
    await p.click('.viewswitch [aria-label="Tableau"]'); await p.waitForTimeout(700);
    await p.selectOption('.lanesel select', 'personne'); await p.waitForTimeout(700);
    await p.click('[aria-label="Carte seule"]'); await p.waitForTimeout(700);
    await p.screenshot({ path: OUT + 'vue-tableau.png' });
    await p.selectOption('.lanesel select', 'aucun');
    await p.click('.viewswitch [aria-label="Calendrier"]'); await p.waitForTimeout(900);
    await p.screenshot({ path: OUT + 'vue-calendrier.png' });
    // Arbre à colonnes, puis filtré, puis la charge sur la fenêtre de la nuit de bascule
    await p.click('[aria-label="Afficher le panneau"]'); await p.waitForTimeout(300);
    await p.click('.viewswitch [aria-label="Arbre"]'); await p.waitForTimeout(900);
    await p.locator('.tasklist.tv tr:has-text("Préconfig. switchs cœur") .tv-name').click(); await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'vue-arbre.png' });
    await p.selectOption('.tv-filters label:has-text("Affecté à") select', { label: 'Karim Benali' });
    await p.selectOption('.tv-filters label:has-text("Afficher") select', 'ouvertes');
    await p.click('[aria-label="Carte seule"]'); await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'vue-arbre-filtre.png' });
    await p.click('.tv-filters >> text=Tout afficher'); await p.waitForTimeout(300);
    await p.click('.viewswitch [aria-label="Charge"]'); await p.waitForTimeout(1000);
    await p.selectOption('.ld-bar label:has-text("Période") select', 'fenetre'); await p.waitForTimeout(700);
    await p.screenshot({ path: OUT + 'vue-charge.png' });
    await p.click('[aria-label="Afficher le panneau"]'); await p.waitForTimeout(400);
    await p.click('.viewswitch [aria-label="Carte"]'); await p.waitForTimeout(600);
    await p.click('nav.tabs >> text=Mes tâches'); await p.waitForTimeout(1200);
    await p.screenshot({ path: OUT + 'mes-taches.png' });
    await p.click('nav.tabs >> text=Accueil'); await p.waitForTimeout(1500);
    await p.screenshot({ path: OUT + 'accueil.png' });
    await p.click('nav.tabs >> text=Mind map'); await p.waitForTimeout(1200);

    // 3 quinquies. Annuler et corbeille de la carte, sur l'intervention wifi
    await p.selectOption('select[aria-label=Intervention]', { label: "BDX-WIFI · Wifi de l'entrepôt de Bordeaux" });
    await p.waitForTimeout(1500);
    p.once('dialog', (d) => d.accept());
    await tile(p, 'Site survey prédictif').click(); await p.waitForTimeout(500);
    await p.click('.panel .btn.danger'); await p.waitForTimeout(1200);
    await p.click('.mapbar [aria-label="Corbeille"]'); await p.waitForTimeout(800);
    await p.screenshot({ path: OUT + 'annuler-corbeille.png' });
    await p.click('.mapbar [aria-label="Corbeille"]');
    await p.keyboard.press('Control+z'); await p.waitForTimeout(1200);
    await p.selectOption('select[aria-label=Intervention]', { label: PROJECT }); await p.waitForTimeout(1500);

    // 4. Plan d'adressage
    await p.click("text=Plan d'adressage"); await p.waitForTimeout(1200);
    await p.screenshot({ path: OUT + 'plan-adressage.png' });

    // 5. Membres
    await p.click('text=Membres'); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'membres.png' });

    // 6. Création depuis un document Excel
    await p.click('text=Nouvelle intervention'); await p.waitForTimeout(800);
    await p.locator('input[type=file]').first().setInputFiles(XLSX);
    await p.waitForTimeout(2500);
    const card = p.locator('section, .card, form, div').filter({ hasText: 'Créer une intervention depuis un document' }).last();
    const title = p.locator('input[value="planning-renouvellement-postes"]');
    if (await title.count()) await title.fill('Renouvellement des postes, agence de Rennes');
    const code = p.locator('input[value^="PLANNING-"]');
    if (await code.count()) await code.fill('REN-POSTES');
    await card.screenshot({ path: OUT + 'import-document.png' });
    await ctx.close();

    // 7. Personnalisation (administrateur)
    const a = await session(b, 'admin@demo.fr');
    await a.p.click('text=Personnalisation'); await a.p.waitForTimeout(1000);
    await a.p.screenshot({ path: OUT + 'personnalisation.png' });
    await a.ctx.close();
  }

  if (!only || only === 'diagrammes') {
    // Vue Diagramme, le 10 mars à midi (préparation en cours) : catalogue, puis quelques modèles
    const { ctx, p } = await session(b, 'camille.durand@demo.fr', {}, '2027-03-10T11:00:00Z');
    await p.click('.viewswitch [aria-label="Diagramme"]'); await p.waitForTimeout(800);
    await p.click('[aria-label="Carte seule"]'); await p.waitForTimeout(700);
    await p.click('.diagpick'); await p.waitForTimeout(400);
    await p.screenshot({ path: OUT + 'diagramme-catalogue.png' });
    const shots = [
      ['pert', 'Réseau PERT'], ['couloirs', 'Diagramme en couloirs'], ['ishikawa', "Diagramme d'Ishikawa"],
      ['gantt-reel', 'Gantt prévu / réel'], ['gantt-personnes', 'Gantt par personne'], ['roadmap', 'Roadmap'],
      ['burndown', 'Burndown'], ['courbe-s', 'Courbe en S et valeur acquise'], ['eisenhower', "Matrice d'Eisenhower"],
      ['risques', 'Matrice des risques'], ['parties-prenantes', 'Carte des parties prenantes'], ['swot', 'Matrice SWOT'],
      ['moscow', 'Priorités MoSCoW'], ['itil', 'Circuit des changements ITIL'], ['applications', 'Carte des dépendances applicatives'],
    ];
    for (const [name, label] of shots) {
      if (!(await p.locator('.diaggallery').count())) { await p.click('.diagpick'); await p.waitForTimeout(300); }
      await p.click(`.diaggallery button:has-text("${label}")`); await p.waitForTimeout(900);
      await p.screenshot({ path: OUT + `diagramme-${name}.png` });
    }
    // Le registre saisi sous le dessin, déplié
    await p.click('.regedit > summary'); await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'diagramme-registre.png' });
    await p.click('.regedit > summary'); await p.waitForTimeout(300);
    await p.click('[aria-label="Afficher le panneau"]'); await p.waitForTimeout(400);
    await ctx.close();
  }

  if (!only || only === 'gif') {
    const { ctx, p } = await session(b, 'camille.durand@demo.fr', {
      viewport: { width: 1440, height: 810 },
      recordVideo: { dir: path.join(os.tmpdir(), 'mind-mapper-video-' + MODE), size: { width: 1440, height: 810 } },
    });
    await p.click('[aria-label="Plein écran"]'); await p.waitForTimeout(500);
    await p.click('.react-flow__controls-fitview'); await p.waitForTimeout(1000);
    await zoomOn(p, 'Plan de retour arrière', 4);
    await p.waitForTimeout(600);
    // Les personnes à glisser sont dans la petite fenêtre « Affecter » de la barre d'outils
    await p.click('[aria-label="Affecter des personnes"]'); await p.waitForTimeout(600);
    // Glisser Thomas sur le plan de retour arrière
    const chip = p.locator('.pop .pill').filter({ hasText: /^Thomas Lefèvre$/ }).first();
    const cb = await chip.boundingBox();
    const tb = await tile(p, 'Plan de retour arrière').boundingBox();
    await p.mouse.move(cb.x + cb.width / 2, cb.y + cb.height / 2);
    await p.mouse.down();
    await p.mouse.move(tb.x + tb.width / 2, tb.y + tb.height / 2, { steps: 35 });
    await p.waitForTimeout(250);
    await p.mouse.up();
    await p.waitForTimeout(1200);
    await p.keyboard.press('Escape');
    // Déplacer une tuile
    const rb = await tile(p, 'Règles firewall').boundingBox();
    await p.mouse.move(rb.x + 60, rb.y + 12);
    await p.mouse.down();
    await p.mouse.move(rb.x + 200, rb.y + 10, { steps: 30 });
    await p.mouse.up();
    await p.waitForTimeout(900);
    // Ouvrir la tâche et cocher un point
    await tile(p, 'Plan de retour arrière').click(); await p.waitForTimeout(900);
    const items = p.locator('label:has-text("Sauvegardes vérifiées") input[type=checkbox], li:has-text("Sauvegardes vérifiées") input[type=checkbox]').first();
    if (await items.count()) { await items.click(); await p.waitForTimeout(1200); }
    // Remettre la disposition et finir sur une vue d'ensemble
    p.once('dialog', (d) => d.accept());
    await p.click('[aria-label="Réorganiser"]').catch(() => {}); await p.waitForTimeout(900);
    await p.click('.react-flow__controls-fitview'); await p.waitForTimeout(1500);
    await ctx.close();
  }
  await b.close();
})();
