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
  // La carte se recadre seule pendant 2,5 s, le temps que les tuiles prennent leur taille réelle.
  await p.waitForTimeout(3000);
  return { ctx, p };
}

const tile = (p, t) => p.locator(`.react-flow__node:has-text("${t}")`).first();
// Clic sur le titre de la tuile : son milieu peut tomber sur une case de check-list.
const openTile = (p, t) => tile(p, t).click({ position: { x: 60, y: 8 } });

async function zoomOn(p, t, steps) {
  const box = await tile(p, t).boundingBox();
  // Juste à gauche de la tuile : sur la tuile, la molette fait défiler sa check-list au lieu de zoomer.
  await p.mouse.move(box.x - 20, box.y + box.height / 2);
  for (let i = 0; i < steps; i++) { await p.mouse.wheel(0, -100); await p.waitForTimeout(120); }
  await p.waitForTimeout(500);
}

(async () => {
  const b = await chromium.launch({ args: ['--lang=fr-FR'] });
  const only = process.argv[2];

  if (!only || only === 'stills') {
    const { ctx, p } = await session(b, 'camille.durand@demo.fr');
    // 1. Carte avec une tâche ouverte : l'écran principal
    await openTile(p, 'Préconfig. switchs cœur');
    await zoomOn(p, 'Plan de retour arrière', 8);
    await p.screenshot({ path: OUT + 'carte-et-checklist.png' });

    // 2. Carte entière, plein écran
    await p.click('[aria-label="Plein écran"]'); await p.waitForTimeout(600);
    await p.click('[aria-label="Carte seule"]'); await p.waitForTimeout(600);
    await p.click('.react-flow__controls-fitview'); await p.waitForTimeout(800);
    await p.screenshot({ path: OUT + 'carte-plein-ecran.png' });
    await p.keyboard.press('Escape'); await p.waitForTimeout(400);
    await p.click('[aria-label="Afficher le panneau"]').catch(() => {}); await p.waitForTimeout(400);

    // 3. Panneau en grand sur le Go / No go
    await openTile(p, 'Go / No go'); await p.waitForTimeout(400);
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
    // Reclasser dans l'arbre : flèches au survol, puis une tâche glissée au-dessus d'une autre
    await p.click('.viewswitch [aria-label="Arbre"]'); await p.waitForTimeout(800);
    await p.click('[aria-label="Carte seule"]'); await p.waitForTimeout(500);
    {
      const src = p.locator('.tasklist.tv tr:has-text("Plan de retour arrière")').first();
      const dst = p.locator('.tasklist.tv tr:has-text("Règles firewall")').first();
      await src.hover(); await p.waitForTimeout(300);
      const grip = src.locator('.grip');
      const db = await dst.boundingBox();
      await grip.hover();
      await p.mouse.down();
      await p.mouse.move(db.x + 300, db.y + 6, { steps: 12 });
      await p.mouse.move(db.x + 320, db.y + 5, { steps: 4 });
      await p.waitForTimeout(400);
      const r = await p.locator('.tasklist.tv').boundingBox();
      await p.screenshot({ path: OUT + 'reclasser.png', clip: { x: r.x, y: r.y, width: Math.min(r.width, 1100), height: 560 } });
      await p.keyboard.press('Escape');
      await p.mouse.up(); await p.waitForTimeout(600);
      // Si le dépôt a eu lieu malgré Échap, on l'annule
      const rows = await p.locator('.tasklist.tv tr .tv-name').allInnerTexts();
      if (rows.findIndex((x) => x.includes('Plan de retour')) < rows.findIndex((x) => x.includes('Règles firewall'))) {
        await p.keyboard.press('Control+z'); await p.waitForTimeout(800);
      }
    }
    await p.click('[aria-label="Afficher le panneau"]'); await p.waitForTimeout(300);
    // Chronologie : noms au bout des barres, la phase Cadrage repliée sur sa barre de synthèse
    await p.click('nav.tabs >> text=Chronologie'); await p.waitForTimeout(1500);
    if ((await p.getAttribute('[aria-label="Noms"]', 'aria-pressed')) !== 'true') await p.click('[aria-label="Noms"]');
    await p.click('[aria-label="Replier « Cadrage »"]'); await p.waitForTimeout(600);
    await p.screenshot({ path: OUT + 'chronologie.png' });
    await p.click('[aria-label="Déplier « Cadrage »"]'); await p.waitForTimeout(300);
    await p.click('nav.tabs >> text=Mind map'); await p.waitForTimeout(1000);
    await p.click('.viewswitch [aria-label="Carte"]'); await p.waitForTimeout(600);
    await p.click('nav.tabs >> text=Mes tâches'); await p.waitForTimeout(1200);
    await p.screenshot({ path: OUT + 'mes-taches.png' });
    await p.click('nav.tabs >> text=Accueil'); await p.waitForTimeout(1500);
    await p.screenshot({ path: OUT + 'accueil.png' });
    // Équipes : l'équipe de Camille, puis la fiche d'un membre ouverte depuis l'accueil
    await p.click('nav.tabs >> text=Équipes'); await p.waitForTimeout(1200);
    await p.screenshot({ path: OUT + 'equipes.png' });
    await p.click('nav.tabs >> text=Accueil'); await p.waitForTimeout(1200);
    await p.locator('.w-personnes .rowtitle').first().click(); await p.waitForTimeout(1200);
    await p.screenshot({ path: OUT + 'fiche-membre.png' });
    await p.click('nav.tabs >> text=Mind map'); await p.waitForTimeout(1200);

    // 3 quinquies. Annuler et corbeille de la carte, sur l'intervention wifi
    await p.selectOption('select[aria-label=Intervention]', { label: "BDX-WIFI · Wifi de l'entrepôt de Bordeaux" });
    await p.waitForTimeout(1500);
    p.once('dialog', (d) => d.accept());
    await openTile(p, 'Site survey prédictif'); await p.waitForTimeout(500);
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
    // Journal de sécurité, avec la ligne laissée par l'accès de secours (secours-demo.py)
    await a.p.click('nav.tabs >> text=Serveur'); await a.p.waitForTimeout(1200);
    {
      const card = a.p.locator('.card:has(h2:text-is("Sécurité"))').first();
      const h = card.locator('h3:has-text("Derniers événements")');
      await h.scrollIntoViewIfNeeded(); await a.p.waitForTimeout(400);
      const hb = await h.boundingBox();
      const cb = await card.boundingBox();
      await a.p.screenshot({ path: OUT + 'securite-journal.png', clip: { x: cb.x, y: hb.y - 12, width: cb.width, height: Math.min(360, cb.y + cb.height - hb.y + 12) } });
    }
    await a.ctx.close();
  }

  if (!only || only === 'checklists') {
    // Check-lists dépliées dans les vues en lignes : arbre, liste, tableau, Mes tâches.
    const { ctx, p } = await session(b, 'camille.durand@demo.fr');
    // Un tableau collé (VM, hôte, IP) sur « Migration des VM », s'il n'y est pas déjà.
    await p.evaluate(async () => {
      const { csrf_token: csrf } = await (await fetch('/api/auth/me')).json();
      const pr = (await (await fetch('/api/projects')).json()).find((x) => x.code === 'NTE-DC27');
      const n = (await (await fetch(`/api/projects/${pr.id}/nodes`)).json()).find((x) => x.title === 'Migration des VM');
      if (n.checklist_columns) return;
      const rows = [['SRV-AD-01', 'ESX-NTE-03', '10.69.20.11', true], ['SRV-FIC-02', 'ESX-NTE-03', '10.69.20.12', true],
        ['SRV-ERP-01', 'ESX-NTE-04', '10.69.20.21', false], ['SRV-SQL-01', 'ESX-NTE-04', '10.69.20.22', false]];
      await fetch(`/api/projects/${pr.id}/nodes/${n.id}/checklist/paste`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({ columns: ['VM', 'Hôte cible', 'Nouvelle IP'], items: rows.map(([a, h, ip, done]) => ({ label: a, cells: [a, h, ip], is_done: done })) }),
      });
    });
    await p.reload(); await p.waitForTimeout(1500);
    await p.selectOption('select[aria-label=Intervention]', { label: PROJECT }); await p.waitForTimeout(600);
    await p.click('nav.tabs >> text=Mind map'); await p.waitForTimeout(1500);
    await p.click('.viewswitch [aria-label="Arbre"]'); await p.waitForTimeout(900);
    await p.click('[aria-label="Carte seule"]'); await p.waitForTimeout(500);
    await p.click('.tv-tools .clswitch'); await p.waitForTimeout(500);
    await p.locator('.tasklist.tv tr:has-text("Préconfig. switchs cœur") .clchip').click(); await p.waitForTimeout(300);
    await p.screenshot({ path: OUT + 'vue-arbre-checklists.png' });
    // Liste : tout replié, puis deux tâches dépliées à la main
    await p.click('.viewswitch [aria-label="Liste"]'); await p.waitForTimeout(900);
    await p.click('.lv-bar .clswitch'); await p.waitForTimeout(300);
    await p.locator('.lrow:has-text("Migration des VM") .clchip').click();
    await p.locator('.lrow:has-text("Re-IP des serveurs") .clchip').click(); await p.waitForTimeout(400);
    await p.screenshot({ path: OUT + 'vue-liste-checklists.png' });
    await p.click('.viewswitch [aria-label="Tableau"]'); await p.waitForTimeout(800);
    await p.click('.boardhead .clswitch'); await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'vue-tableau-checklists.png' });
    await p.click('.boardhead .clswitch');
    await p.click('[aria-label="Afficher le panneau"]'); await p.waitForTimeout(300);
    await p.click('nav.tabs >> text=Mes tâches'); await p.waitForTimeout(1200);
    await p.click('.mytasks .clswitch'); await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'mes-taches-checklists.png' });
    await ctx.close();
  }

  if (!only || only === 'recette') {
    // Recette : la vue Recette (procès-verbal vivant), puis le panneau d'une tâche validée avec réserves.
    const { ctx, p } = await session(b, 'camille.durand@demo.fr');
    await p.click('.viewswitch [aria-label="Recette"]'); await p.waitForTimeout(1000);
    await p.locator('.acclist li:has-text("Inventaire baies et flux") .fold').click(); await p.waitForTimeout(500);
    await p.locator('.acclist li:has-text("Inventaire baies et flux") .accname').click(); await p.waitForTimeout(700);
    await p.screenshot({ path: OUT + 'recette-vue.png' });
    // Sur la carte : la pastille de recette sur les tuiles, et la fiche dans le panneau.
    await p.click('.viewswitch [aria-label="Carte"]'); await p.waitForTimeout(1500);
    await openTile(p, 'Câblage des baies'); await p.waitForTimeout(600);
    await zoomOn(p, 'Câblage des baies', 6);
    await p.locator('.panel .accard').scrollIntoViewIfNeeded(); await p.waitForTimeout(400);
    await p.screenshot({ path: OUT + 'recette-panneau.png' });
    await ctx.close();
  }

  if (!only || only === 'temps') {
    // Disponibilités, temps passé et planning de référence. L'horloge est placée deux jours avant
    // la bascule, pendant la préparation : la semaine affichée est celle de la nuit d'intervention.
    const { ctx, p } = await session(b, 'camille.durand@demo.fr', {}, '2027-03-10T09:00:00+01:00');
    // Chronologie comparée au planning validé en comité : glissements et position d'origine
    await p.click('nav.tabs >> text=Chronologie'); await p.waitForTimeout(1500);
    await p.locator('.ganttview').evaluate((e) => e.scrollTo(0, 560)); await p.waitForTimeout(400);
    await p.screenshot({ path: OUT + 'reference-glissements.png' });
    await p.click('[aria-label="Références"]'); await p.waitForTimeout(600);
    await p.locator('.ganttview').evaluate((e) => e.scrollTo(0, 0)); await p.waitForTimeout(300);
    await p.screenshot({ path: OUT + 'reference-figer.png' });
    await p.click('[aria-label="Références"]');
    // Panneau d'une tâche : congé signalé, puis temps passé
    await p.click('.glname:has-text("Mise en supervision")'); await p.waitForTimeout(900);
    await p.locator('.panel .avwarn').scrollIntoViewIfNeeded(); await p.waitForTimeout(300);
    await p.screenshot({ path: OUT + 'absence-signalee.png' });
    await p.click('.glname:has-text("Câblage des")'); await p.waitForTimeout(900);
    await p.locator('.panel .timespent').scrollIntoViewIfNeeded(); await p.waitForTimeout(300);
    await p.screenshot({ path: OUT + 'temps-passe-tache.png' });
    // Écran Temps : feuille de temps de Karim, planning des disponibilités, prévu et réel
    await p.click('nav.tabs >> text=Temps'); await p.waitForTimeout(1200);
    await p.click('[role=tab]:has-text("Feuille de temps")'); await p.waitForTimeout(600);
    await p.selectOption('.sheet select', { label: 'Karim Benali' }); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'feuille-de-temps.png' });
    await p.click('[role=tab]:has-text("Disponibilités")'); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'disponibilites.png' });
    await p.click('[role=tab]:has-text("Prévu et réel")'); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'prevu-reel.png' });
    await p.click('[role=tab]:has-text("Feuille de temps")');
    // Charge : capacité de chacun, temps partiel et absences déduits
    await p.click('nav.tabs >> text=Mind map'); await p.waitForTimeout(2000);
    await p.click('.viewswitch [aria-label="Charge"]'); await p.waitForTimeout(1200);
    await p.screenshot({ path: OUT + 'charge-disponibilites.png' });
    await ctx.close();
  }

  if (!only || only === 'changements') {
    // Demandes de changement : la RFC approuvée dépliée, celle qui attend l'avis de Camille, puis le
    // calendrier de mars 2027 (créneau du vendredi soir, gel de fin de trimestre). L'horloge est
    // placée quelques jours avant la bascule pour que le calendrier s'ouvre sur le bon mois.
    const { ctx, p } = await session(b, 'camille.durand@demo.fr', {}, '2027-03-08T10:00:00+01:00');
    await p.click('nav.tabs >> text=Changements'); await p.waitForTimeout(1500);
    await p.click('text=Déménagement des baies A1'); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'changements-demande.png', fullPage: true });
    await p.click('text=Bascule du routage inter-sites'); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'changements-avis.png', fullPage: true });
    await p.click('.seg >> text=Calendrier'); await p.waitForTimeout(1200);
    await p.screenshot({ path: OUT + 'changements-calendrier.png' });
    await ctx.close();
  }

  if (!only || only === 'livrables') {
    // Livrables : le DAT ouvert, texte du modèle à gauche et aperçu rempli par l'intervention à droite.
    const { ctx, p } = await session(b, 'camille.durand@demo.fr', {}, '2027-03-08T10:00:00+01:00');
    await p.click('nav.tabs >> text=Livrables'); await p.waitForTimeout(1500);
    await p.click('text=DAT du datacenter de Nantes Est'); await p.waitForTimeout(2500);
    await p.locator('.docedit').scrollIntoViewIfNeeded(); await p.waitForTimeout(300);
    await p.screenshot({ path: OUT + 'livrables-editeur.png' });
    await ctx.close();
  }

  if (!only || only === 'couleurs') {
    // Couleurs de repérage : une couleur par phase (les tâches la reprennent), une tâche en rouge,
    // puis la fenêtre de choix, la carte, l'arbre et le tableau.
    const { ctx, p } = await session(b, 'camille.durand@demo.fr');
    const pick = async (title, color, shot) => {
      await openTile(p, title); await p.waitForTimeout(400);
      await p.click('.colorrow .colorbtn'); await p.waitForTimeout(300);
      if (shot) await p.screenshot({ path: OUT + shot });
      await p.click(`.popover .sw[aria-label="${color}"]`); await p.waitForTimeout(700);
    };
    for (const [title, color] of [['Cadrage', 'Bleu'], ['Préparation', 'Ambre'], ['Nuit de bascule', 'Violet'], ['Recette et supervision', 'Vert'], ['Clôture', 'Ardoise']]) {
      await pick(title, color);
    }
    await zoomOn(p, 'Préparation', 7);
    await pick('Plan de retour arrière', 'Rouge', 'couleurs-choix.png');
    await p.keyboard.press('Escape');
    await p.screenshot({ path: OUT + 'couleurs-carte.png' });
    await p.click('.viewswitch [aria-label="Arbre"]'); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'couleurs-arbre.png' });
    await p.click('.viewswitch [aria-label="Tableau"]'); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'couleurs-tableau.png' });
    // On remet la démo sans couleurs pour les autres captures.
    await p.click('.viewswitch [aria-label="Carte"]'); await p.waitForTimeout(1500);
    for (const title of ['Cadrage', 'Préparation', 'Nuit de bascule', 'Recette et supervision', 'Clôture', 'Plan de retour arrière']) {
      await openTile(p, title); await p.waitForTimeout(300);
      await p.click('.colorrow .colorbtn'); await p.waitForTimeout(200);
      await p.click('.popover .swnone'); await p.waitForTimeout(500);
    }
    await ctx.close();
  }

  if (!only || only === 'personnalisation-couleurs') {
    // Personnalisation des couleurs : couleurs de l'organisation collées en hex, RGB et HSL, une palette
    // de thème créée à la main, puis le choix de couleur d'une tâche qui les propose. Tout est remis
    // d'origine à la fin.
    const a = await session(b, 'admin@demo.fr');
    await a.p.click('text=Personnalisation'); await a.p.waitForTimeout(1000);
    const sec = a.p.locator('.card:has(h2:text-is("Couleurs des tâches"))').first();
    await sec.locator('summary:has-text("plusieurs couleurs")').click();
    await sec.locator('textarea').fill('#ffd800 Jaune charte\nBleu nuit rgb(20, 30, 70)\nhsl(160, 60%, 35%) Vert client\n#e4572e Corail astreinte');
    await sec.locator('button:has-text("Ajouter à la liste")').click(); await a.p.waitForTimeout(300);
    await sec.locator('.palset:has-text("Adaptée au daltonisme")').click();
    await sec.locator('select[aria-label="Format d\'affichage des couleurs"]').first().selectOption('rgb');
    await sec.scrollIntoViewIfNeeded(); await a.p.waitForTimeout(400);
    await sec.screenshot({ path: OUT + 'personnalisation-couleurs.png' });
    await sec.locator('select[aria-label="Format d\'affichage des couleurs"]').first().selectOption('hex');
    await sec.locator('button:text-is("Enregistrer")').click(); await a.p.waitForTimeout(800);
    // Palette de thème perso : partie de Glacier, fond et cartes retouchés.
    const th = a.p.locator('.card:has(h2:text-is("Thème et apparence"))').first();
    await th.locator('button:has-text("Nouvelle palette")').click(); await a.p.waitForTimeout(300);
    await th.locator('.paledit input').first().fill('Charte LAB-INF0');
    const field = async (label, v) => {
      const i = th.locator(`.paledit input[aria-label="${label} : code (hex, RGB ou HSL)"]`);
      await i.fill(v); await i.press('Enter');
    };
    await field('Fond de page', 'hsl(48, 60%, 94%)');
    await field('Bordures', 'rgb(226, 214, 160)');
    await th.locator('.field:has(.presets)').scrollIntoViewIfNeeded(); await a.p.waitForTimeout(500);
    await th.locator('.field:has(.presets)').screenshot({ path: OUT + 'personnalisation-palette.png' });
    await th.locator('button:has-text("Annuler les modifications")').click();
    await a.ctx.close();

    const { ctx, p } = await session(b, 'camille.durand@demo.fr');
    await openTile(p, 'Préparation'); await p.waitForTimeout(400);
    await p.click('.colorrow .colorbtn'); await p.waitForTimeout(300);
    const pop = await p.locator('.popover').boundingBox();
    await p.screenshot({ path: OUT + 'couleurs-organisation.png', clip: { x: pop.x - 16, y: pop.y - 16, width: pop.width + 32, height: pop.height + 32 } });
    await p.keyboard.press('Escape');
    await ctx.close();

    const r = await session(b, 'admin@demo.fr');
    await r.p.click('text=Personnalisation'); await r.p.waitForTimeout(800);
    r.p.on('dialog', (d) => d.accept());
    await r.p.locator('.card:has(h2:text-is("Couleurs des tâches")) button:has-text("Revenir à l\'origine")').click();
    await r.p.waitForTimeout(800);
    await r.ctx.close();
  }

  if (!only || only === 'exports') {
    // Menu d'export dans l'arbre filtré sur les tâches ouvertes, puis dans la chronologie.
    const { ctx, p } = await session(b, 'camille.durand@demo.fr', { acceptDownloads: true });
    await p.click('.viewswitch [aria-label="Arbre"]'); await p.waitForTimeout(900);
    await p.selectOption('.tv-filters select >> nth=0', 'ouvertes'); await p.waitForTimeout(500);
    await p.click('.mapbar .exportbtn'); await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'export-menu.png' });
    // Le classeur part bien, au nom de la vue
    const [dl] = await Promise.all([p.waitForEvent('download'), p.click('.exportpop button:has-text("Classeur Excel")')]);
    console.log('export :', dl.suggestedFilename());
    await p.selectOption('.tv-filters select >> nth=0', 'toutes');
    await ctx.close();
  }

  if (!only || only === 'themes-export') {
    // Thèmes des fichiers exportés : l'éditeur de la Personnalisation sur « Océan », puis le choix
    // du thème dans le bouton Exporter, avec « Mes couleurs » ajustées. Rien n'est enregistré.
    const a = await session(b, 'admin@demo.fr');
    await a.p.click('text=Personnalisation'); await a.p.waitForTimeout(1000);
    const sec = a.p.locator('.card:has(h2:text-is("Thèmes des fichiers exportés"))').first();
    await sec.locator('.xtcard:has-text("Océan")').click(); await a.p.waitForTimeout(300);
    await sec.scrollIntoViewIfNeeded(); await a.p.waitForTimeout(500);
    await sec.screenshot({ path: OUT + 'themes-export-personnalisation.png' });
    await a.ctx.close();

    const { ctx, p } = await session(b, 'camille.durand@demo.fr', { viewport: { width: 1600, height: 1300 } });
    await p.click('.viewswitch [aria-label="Arbre"]'); await p.waitForTimeout(900);
    await p.click('.mapbar .exportbtn'); await p.waitForTimeout(500);
    await p.click('.exportpop .xtcard:has-text("Mes couleurs")'); await p.waitForTimeout(300);
    await p.click('.exportpop .xtadjust summary'); await p.waitForTimeout(300);
    const pick = p.locator('.exportpop .palset:has-text("Bandeau")');
    await pick.click(); await p.waitForTimeout(300);
    const pop = p.locator('.exportpop');
    const fill = async (label, v) => {
      const i = pop.locator(`input[aria-label="${label} : code (hex, RGB ou HSL)"]`);
      await i.fill(v); await i.press('Enter');
    };
    await fill('Couleur du fond', '#fefce8');
    await fill('Couleur du bandeau', '#7c2d12');
    await p.waitForTimeout(300);
    await pop.screenshot({ path: OUT + 'themes-export-menu.png' });
    await ctx.close();
  }

  if (!only || only === 'modeles-powerpoint') {
    // Modèle PowerPoint de la société : import du modèle fictif « Ardent Réseaux » (fabriqué par
    // modele-societe.py), rubrique de la Personnalisation, puis choix dans le bouton Exporter.
    // Le modèle est supprimé à la fin : la démo revient à son état d'origine.
    const modele = process.env.MODELE || path.join(os.tmpdir(), 'ardent-reseaux.potx');
    const a = await session(b, 'admin@demo.fr');
    await a.p.click('text=Personnalisation'); await a.p.waitForTimeout(1000);
    const sec = a.p.locator('.card:has(h2:text-is("Modèles PowerPoint de la société"))').first();
    if (!(await sec.locator('.xtcard').count())) {
      await sec.locator('input[type=file]').first().setInputFiles(modele);
      await sec.locator('.xtcard').first().waitFor();
      await sec.locator('button:text-is("Utiliser par défaut")').click(); await a.p.waitForTimeout(800);
      await sec.locator('input[maxlength="80"]').fill('Ardent Réseaux 2027');
      await sec.locator('button:text-is("Renommer")').click(); await a.p.waitForTimeout(800);
    }
    await sec.scrollIntoViewIfNeeded(); await a.p.waitForTimeout(800);
    await sec.screenshot({ path: OUT + 'modeles-powerpoint-personnalisation.png' });

    const { ctx, p } = await session(b, 'camille.durand@demo.fr', { viewport: { width: 1600, height: 1300 } });
    await p.click('.viewswitch [aria-label="Arbre"]'); await p.waitForTimeout(900);
    await p.click('.mapbar .exportbtn'); await p.waitForTimeout(900);
    await p.locator('.exportpop .ctprev img').first().waitFor().catch(() => {});
    await p.waitForTimeout(400);
    await p.locator('.exportpop').screenshot({ path: OUT + 'modeles-powerpoint-menu.png' });
    await ctx.close();

    a.p.once('dialog', (d) => d.accept());
    await sec.locator('button:text-is("Supprimer")').click(); await a.p.waitForTimeout(800);
    await a.ctx.close();
  }

  if (!only || only === 'couts') {
    // Modules Coûts et Portefeuille : l'administrateur les active et règle les taux, la cheffe de projet
    // saisit un budget et quelques dépenses, puis on capture la rubrique, l'onglet Coûts, le panneau
    // d'une tâche et le portefeuille. Tout est remis d'origine à la fin (modules coupés, montants vidés).
    const { request } = require('playwright');
    const api = async (email) => {
      const r = await request.newContext({ baseURL: 'http://localhost:5173' });
      const res = await r.post('/api/auth/login', { data: { email, password: PASS } });
      const csrf = (await res.json()).csrf_token;
      const call = async (method, url, data) => {
        const out = await r.fetch(url, { method, data, headers: { 'X-CSRF-Token': csrf } });
        if (!out.ok()) throw new Error(`${method} ${url} : ${out.status()} ${await out.text()}`);
        return out.json().catch(() => null);
      };
      return { r, call };
    };
    const admin = await api('admin@demo.fr');
    const modules = (on) => ({
      costs: { enabled: on, currency: 'EUR', default_rate: 55, done_counts_planned: true, visible_to: 'chefs', warn_pct: 90 },
      portfolio: { enabled: on, horizon_days: 7 },
    });
    await admin.call('PUT', '/api/admin/settings', { modules: modules(true) });
    const people = await admin.call('GET', '/api/admin/rates');
    const rates = { 'Camille Durand': 85, 'Karim Benali': 70, 'Julie Moreau': 62, 'Thomas Lefèvre': 58, 'Sophie Martin': 65 };
    for (const pr of people) if (rates[pr.name]) await admin.call('PUT', `/api/admin/rates/${pr.id}`, { rate: rates[pr.name] });

    const chef = await api('camille.durand@demo.fr');
    const projects = await chef.call('GET', '/api/projects');
    const byCode = Object.fromEntries(projects.map((x) => [x.code, x]));
    const nte = byCode['NTE-DC27'];
    const nodes = await chef.call('GET', `/api/projects/${nte.id}/nodes`);
    const node = (title) => nodes.find((n) => n.title.startsWith(title));
    await chef.call('PUT', `/api/projects/${nte.id}/budget`, { budget: 48000 });
    const spend = [
      ['Préparation', 12500, 11850.4], ['Préconfig. switchs cœur', 3200, 3480], ['Nuit de bascule', 6000, null],
      ['Recette et supervision', 1500, null], ['Cadrage', 0, 0],
    ];
    for (const [title, planned, actual] of spend) {
      const n = node(title);
      if (n) await chef.call('PUT', `/api/projects/${nte.id}/nodes/${n.id}/costs`, { cost_planned: planned || null, cost_actual: actual });
    }
    // Le temps passé vient de la feuille de temps du jeu de démo : rien à saisir ici.
    const budgets = { 'LYO-SEG': 22000, 'BDX-WIFI': 9500, 'ORB-INT': 15000 };
    for (const [code, v] of Object.entries(budgets)) if (byCode[code]) await chef.call('PUT', `/api/projects/${byCode[code].id}/budget`, { budget: v }).catch(() => {});

    // Rubrique de la personnalisation
    const a = await session(b, 'admin@demo.fr');
    await a.p.click('nav.tabs >> text=Personnalisation'); await a.p.waitForTimeout(1200);
    const sec = a.p.locator('.card:has(h2:text-is("Modules de gestion de projet"))').first();
    await sec.scrollIntoViewIfNeeded(); await a.p.waitForTimeout(500);
    await sec.screenshot({ path: OUT + 'modules-personnalisation.png' });
    await a.ctx.close();

    const { ctx, p } = await session(b, 'camille.durand@demo.fr');
    await openTile(p, 'Préconfig. switchs cœur'); await p.waitForTimeout(600);
    const box = p.locator('fieldset.costs');
    await box.scrollIntoViewIfNeeded(); await p.waitForTimeout(400);
    await p.locator('aside.panel').screenshot({ path: OUT + 'couts-panneau.png' });
    await p.click('nav.tabs >> text=Coûts'); await p.waitForTimeout(1500);
    await p.screenshot({ path: OUT + 'couts-onglet.png' });
    await p.click('nav.tabs >> text=Portefeuille'); await p.waitForTimeout(1500);
    await p.screenshot({ path: OUT + 'portefeuille.png' });
    await p.click('nav.tabs >> text=Projet / Intervention'); await p.waitForTimeout(800);
    await p.locator('nav.tabs').screenshot({ path: OUT + 'onglet-projet-intervention.png' });
    await ctx.close();

    // Remise d'origine
    for (const [title] of spend) {
      const n = node(title);
      if (n) await chef.call('PUT', `/api/projects/${nte.id}/nodes/${n.id}/costs`, { cost_planned: null, cost_actual: null });
    }
    for (const x of projects) await chef.call('PUT', `/api/projects/${x.id}/budget`, { budget: null }).catch(() => {});
    for (const pr of people) if (rates[pr.name]) await admin.call('PUT', `/api/admin/rates/${pr.id}`, { rate: null });
    await admin.call('DELETE', '/api/admin/settings/modules');
    await admin.r.dispose(); await chef.r.dispose();
  }

  if (!only || only === 'secours') {
    // La commande d'accès de secours dans un terminal : texte réel de l'assistant, mis en page en HTML.
    const lines = [
      ['p', 'root@mindmapper:~# '], ['c', 'mind-mapper-secours\n'],
      ['o', "Mind Mapper, accès de secours d'un administrateur\nTapez < pour revenir à la question précédente, q pour quitter sans rien changer.\n\n"],
      ['o', 'Comptes administrateurs locaux :\n  1. admin@corp.local  (Administrateur, TOTP actif)\n'],
      ['o', 'Numéro ou adresse du compte à débloquer [1] : '], ['c', '\n\n'],
      ['o', 'Nouveau mot de passe :\n  1. Générer un mot de passe provisoire, affiché une seule fois (conseillé)\n  2. Le saisir moi-même, sans affichage à l\'écran\nVotre choix [1] : '], ['c', '1\n\n'],
      ['o', 'Retirer la double authentification (téléphone perdu) ? Elle sera à reconfigurer à la connexion. [o/N] '], ['c', 'o\n\n'],
      ['o', "Récapitulatif, rien n'est encore modifié :\n  Compte                     admin@corp.local (Administrateur)\n  Mot de passe               provisoire, généré et affiché à la fin\n  À changer à la connexion   oui\n  Double authentification    retirée, à reconfigurer\n  Blocage anti force brute   levé pour ce compte\n  Sessions ouvertes          toutes fermées\n  Journal d'audit            une ligne « accès de secours » sera ajoutée\n\n"],
      ['o', 'Valider ? o (oui), < (revenir), q (quitter sans rien changer) : '], ['c', 'o\n\n'],
      ['k', "C'est fait.\n"],
      ['o', '  Compte            admin@corp.local\n  Mot de passe      '], ['k', 'iF2H-wj9R-AAqi-TG8P\n'],
      ['o', "                    (provisoire, affiché une seule fois, à changer à la connexion)\n  Sessions fermées  1\n  Double authentification retirée : elle sera reconfigurée à la connexion.\n  L'opération est inscrite dans le journal d'audit (Administration > Sécurité).\n"],
    ];
    const esc = (x) => x.replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const dark = MODE === 'sombre';
    const body = lines.map(([k, x]) => `<span class="${k}">${esc(x)}</span>`).join('');
    const html = `<!doctype html><meta charset="utf-8"><style>
      body{margin:0;padding:24px;background:${dark ? '#0d1117' : '#f6f8fa'};font-family:'JetBrains Mono','DejaVu Sans Mono',monospace}
      .w{width:1040px;border-radius:10px;overflow:hidden;box-shadow:0 8px 30px rgba(0,0,0,.25);background:${dark ? '#161b22' : '#1f2430'}}
      .t{height:30px;background:${dark ? '#21262d' : '#2b3140'};display:flex;align-items:center;gap:8px;padding:0 12px;color:#9aa4b2;font-size:13px}
      .t i{width:12px;height:12px;border-radius:50%;display:inline-block}
      pre{margin:0;padding:18px 20px;color:#d6dde6;font-size:14px;line-height:1.5;white-space:pre-wrap}
      .p{color:#7ee787}.c{color:#ffffff;font-weight:700}.k{color:#ffd166;font-weight:700}
    </style><div class="w"><div class="t"><i style="background:#ff5f56"></i><i style="background:#ffbd2e"></i><i style="background:#27c93f"></i>&nbsp; ssh root@mindmapper</div><pre>${body}</pre></div>`;
    const ctx = await b.newContext({ viewport: { width: 1100, height: 900 }, deviceScaleFactor: 1 });
    const p = await ctx.newPage();
    // Page écrite dans un fichier temporaire puis ouverte : son texte est fixé ici, rien ne vient de l'extérieur.
    const page = path.join(os.tmpdir(), `mind-mapper-terminal-${MODE}.html`);
    require('fs').writeFileSync(page, html);
    // Chemin fabriqué ici à partir du dossier temporaire : aucune donnée extérieure n'y entre.
    await p.goto('file://' + page); // nosemgrep: javascript.playwright.security.audit.playwright-goto-injection.playwright-goto-injection
    await p.locator('.w').screenshot({ path: OUT + 'acces-secours-terminal.png' });
    await ctx.close();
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

  if (!only || only === 'collaboration') {
    // Commentaires d'une tâche (mention en cours de saisie), rapports planifiés et agenda.
    // Le jeu de démonstration contient déjà les commentaires et les deux rapports ; l'abonnement
    // d'agenda créé ici est révoqué à la fin.
    const { ctx, p } = await session(b, 'camille.durand@demo.fr');
    await openTile(p, 'Préconfig. switchs cœur'); await p.waitForTimeout(1200);
    await p.locator('section.comments').scrollIntoViewIfNeeded();
    await p.locator('section.comments textarea').last().click();
    await p.keyboard.type('Merci à vous deux. @ju');
    await p.waitForTimeout(500);
    await p.screenshot({ path: OUT + 'commentaires.png' });
    await p.locator('section.comments textarea').last().fill('');
    await p.click('nav.tabs >> text=Rapport'); await p.waitForTimeout(1500);
    const sched = p.locator('section.sched');
    await sched.scrollIntoViewIfNeeded();
    await sched.locator('article:has-text("Point hebdo du lundi") button:has-text("Aperçu")').click();
    await p.waitForTimeout(1200);
    await sched.screenshot({ path: OUT + 'rapports-planifies.png' });
    await sched.locator('article:has-text("Point hebdo du lundi") button:has-text("Modifier")').click();
    await p.waitForTimeout(800);
    await p.locator('form.sched-form').screenshot({ path: OUT + 'rapports-planifies-reglage.png' });
    await p.locator('form.sched-form button:has-text("Annuler")').click();
    await p.click('.userchip'); await p.waitForTimeout(1200);
    const ag = p.locator('section[aria-label="Agenda"]');
    await ag.scrollIntoViewIfNeeded();
    await ag.locator('input[name=name]').fill('Mes tâches');
    await ag.locator('select[name=alarm]').selectOption('15');
    await ag.locator('button:has-text("Créer l\'abonnement")').click();
    await p.waitForTimeout(1200);
    await ag.screenshot({ path: OUT + 'agenda.png' });
    await ag.locator('button:has-text("C\'est noté")').click();
    p.once('dialog', (d) => d.accept());
    await ag.locator('li:has-text("Mes tâches") button:has-text("Révoquer")').first().click();
    await p.waitForTimeout(600);
    await ctx.close();
  }

  if (!only || only === 'dessin') {
    // Un plan dessiné à main levée sur une intervention vide, puis sa mise au propre.
    // Les traits viennent de dessin-exemple.json (écriture régulière, comme au stylet).
    const ctx = await b.newContext({ viewport: { width: 1600, height: 1000 }, locale: 'fr-FR', timezoneId: 'Europe/Paris', colorScheme: MODE === 'sombre' ? 'dark' : 'light', deviceScaleFactor: 2 });
    const p = await ctx.newPage();
    const api = 'http://localhost:5173/api';
    const login = await ctx.request.post(api + '/auth/login', { data: { email: 'camille.durand@demo.fr', password: PASS } });
    const csrf = (await login.json()).csrf_token;
    // Le code d'une intervention supprimée reste pris : chaque passage en prend un neuf.
    const code = 'DESSIN-' + Date.now().toString(36).slice(-4).toUpperCase();
    const made = await ctx.request.post(api + '/projects', { data: { code, title: 'Bascule de la messagerie', kind: 'mixte', with_template: false }, headers: { 'X-CSRF-Token': csrf } });
    const pid = (await made.json()).id;
    await p.goto('http://localhost:5173'); await p.waitForTimeout(1500);
    await p.selectOption('select[aria-label=Intervention]', { label: code + ' · Bascule de la messagerie' });
    await p.waitForTimeout(800);
    await p.click('nav.tabs >> text=Mind map'); await p.waitForTimeout(1500);
    await p.click('text=Dessiner le plan à main levée'); await p.waitForTimeout(800);
    const zone = await p.locator('.drawlayer').boundingBox();
    const traits = JSON.parse(require('fs').readFileSync(path.join(__dirname, 'dessin-exemple.json'), 'utf8'));
    for (const t of traits) {
      await p.mouse.move(zone.x + 20 + t[0][0], zone.y + 70 + t[0][1]);
      await p.mouse.down();
      for (const [x, y] of t.slice(1)) await p.mouse.move(zone.x + 20 + x, zone.y + 70 + y);
      await p.mouse.up();
    }
    await p.waitForTimeout(3000);
    await p.screenshot({ path: OUT + 'dessin-a-main-levee.png' });
    await p.click('text=Appliquer à la carte'); await p.waitForTimeout(2500);
    // On referme le calque de dessin pour montrer la carte telle qu'elle reste.
    await p.click('[aria-label="Fermer le dessin"]').catch(() => p.keyboard.press('Escape')); await p.waitForTimeout(600);
    await p.click('.react-flow__controls-fitview'); await p.waitForTimeout(1000);
    await p.screenshot({ path: OUT + 'dessin-mis-au-propre.png' });
    // L'intervention de démonstration ne sert qu'à la capture : elle part à la corbeille.
    await ctx.request.delete(api + '/projects/' + pid, { headers: { 'X-CSRF-Token': csrf } });
    await ctx.close();
  }

  if (!only || only === 'journaux') {
    // Onglet Journaux et verrouillage des comptes. Quelques échecs de connexion d'abord (moins de
    // 20 : au-delà, c'est l'adresse 127.0.0.1 elle-même qui serait bloquée), puis on les lève à la fin.
    const a = await session(b, 'admin@demo.fr');
    const api = 'http://localhost:5173/api';
    for (const [email, n] of [['ancien.prestataire@demo.fr', 6], ['thomas.lefevre@demo.fr', 5]]) {
      for (let i = 0; i < n; i++) await a.ctx.request.post(api + '/auth/login', { data: { email, password: 'Essai-' + i }, failOnStatusCode: false });
    }
    await a.p.click('nav.tabs >> text=Journaux'); await a.p.waitForTimeout(1200);
    await a.p.click('.logtabs >> text=Connexions'); await a.p.waitForTimeout(1200);
    await a.p.screenshot({ path: OUT + 'journaux-connexions.png' });
    await a.p.click('.logtabs >> text=Sécurité'); await a.p.waitForTimeout(1000);
    await a.p.locator('.logtable tbody tr.clickable td.logmsg').first().click(); await a.p.waitForTimeout(400);
    await a.p.screenshot({ path: OUT + 'journaux-securite.png' });
    await a.p.click('summary:has-text("Conservation et envoi syslog")'); await a.p.waitForTimeout(300);
    await a.p.selectOption('.logs details select >> nth=0', 'tls');
    await a.p.fill('input[placeholder="siem.exemple.local"]', 'siem.demo.fr');
    {
      const card = a.p.locator('.logs details.card');
      await card.scrollIntoViewIfNeeded(); await a.p.waitForTimeout(300);
      await card.screenshot({ path: OUT + 'journaux-syslog.png' });
    }
    // Règles de verrouillage et comptes verrouillés (onglet Serveur, carte Sécurité)
    await a.p.click('nav.tabs >> text=Serveur'); await a.p.waitForTimeout(1200);
    {
      const card = a.p.locator('.card:has(h2:text-is("Sécurité"))').first();
      const h = card.locator('h3:has-text("Comptes et identifiants verrouillés")');
      const end = card.locator('button:has-text("Enregistrer le verrouillage")');
      await h.scrollIntoViewIfNeeded(); await a.p.waitForTimeout(400);
      const hb = await h.boundingBox(); const eb = await end.boundingBox(); const cb = await card.boundingBox();
      await a.p.setViewportSize({ width: 1600, height: Math.ceil(Math.max(1000, eb.y + eb.height + 40)) });
      await a.p.waitForTimeout(300);
      const hb2 = await h.boundingBox(); const eb2 = await end.boundingBox();
      await a.p.screenshot({ path: OUT + 'verrouillage.png', clip: { x: cb.x, y: hb2.y - 12, width: cb.width, height: eb2.y + eb2.height - hb2.y + 28 } });
      void hb; void eb;
    }
    const { csrf_token: csrf } = await (await a.ctx.request.get(api + '/auth/me')).json();
    for (const value of ['ancien.prestataire@demo.fr', 'thomas.lefevre@demo.fr']) {
      await a.ctx.request.post(api + '/admin/security/unblock', { data: { kind: 'email', value }, headers: { 'X-CSRF-Token': csrf } });
    }
    await a.ctx.close();
  }

  if (!only || only === 'gif') {
    const { ctx, p } = await session(b, 'camille.durand@demo.fr', {
      viewport: { width: 1440, height: 810 },
      recordVideo: { dir: path.join(os.tmpdir(), 'mind-mapper-video-' + MODE), size: { width: 1440, height: 810 } },
    });
    await p.click('[aria-label="Plein écran"]'); await p.waitForTimeout(500);
    await p.click('.react-flow__controls-fitview'); await p.waitForTimeout(1000);
    await zoomOn(p, 'Plan de retour arrière', 8);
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
    await openTile(p, 'Plan de retour arrière'); await p.waitForTimeout(900);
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
