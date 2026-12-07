// Déplacement d'une grappe de tâches sur la carte, façon pieuvre.
//
// Quand on saisit une tâche qui a des sous-tâches, celles-ci la suivent comme des tentacules :
// chacune est tirée vers sa place par un petit ressort, un peu plus mou à chaque niveau, ce qui
// donne un léger retard élastique. Les liens ondulent tant que les sous-tâches n'ont pas rattrapé
// leur place, puis tout se stabilise.
//
// Ce fichier ne dépend ni de React ni de React Flow : la carte lui donne les positions de départ
// et le décalage de la souris, il rend les positions à afficher à chaque image. Les ondulations
// des liens sont lues par le composant de lien dans `waves`.

export type Vec = { x: number; y: number };

export interface FollowerStart {
  id: string;
  /** Niveau sous la tuile saisie : 1 pour une sous-tâche directe, 2 en dessous, etc. */
  depth: number;
  start: Vec;
}

interface Follower extends FollowerStart {
  pos: Vec;
  vel: Vec;
}

/** Ondulation d'un lien, rangée sous l'identifiant de la tâche qui est au bout du lien. */
export interface Wave { amp: number; phase: number }
export const waves = new Map<string, Wave>();

// Ressort : assez raide pour suivre sans traîner, amorti juste assez pour un petit rebond.
const STIFFNESS = 340;
const DAMPING = 0.52;
const SOFTER_PER_LEVEL = 0.55;
const MAX_STEP = 1 / 120;
const MAX_AMP = 24;

export function stiffness(depth: number): number {
  return STIFFNESS / (1 + SOFTER_PER_LEVEL * Math.max(0, depth - 1));
}

/** Fait avancer un ressort d'un pas de temps dt (secondes), vers la cible. */
export function springStep(pos: Vec, vel: Vec, target: Vec, depth: number, dt: number): void {
  const k = stiffness(depth), c = 2 * DAMPING * Math.sqrt(k);
  let left = Math.min(dt, 0.1);
  while (left > 1e-6) {
    const h = Math.min(left, MAX_STEP);
    vel.x += (k * (target.x - pos.x) - c * vel.x) * h;
    vel.y += (k * (target.y - pos.y) - c * vel.y) * h;
    pos.x += vel.x * h;
    pos.y += vel.y * h;
    left -= h;
  }
}

export function amplitude(lag: number, speed: number): number {
  return Math.min(MAX_AMP, lag * 0.3 + speed * 0.012);
}

type Frame = (positions: Map<string, Vec>) => void;

export class Octopus {
  private followers = new Map<string, Follower>();
  private delta: Vec = { x: 0, y: 0 };
  private released = false;
  private animate = true;
  private time = 0;
  private last: number | null = null;
  private raf = 0;
  private still = false;
  private onFrame: Frame;
  private onEnd: () => void;
  running = false;

  constructor(onFrame: Frame, onEnd: () => void) {
    this.onFrame = onFrame;
    this.onEnd = onEnd;
  }

  /** Début du glisser. Sans animation (réduction des mouvements), les sous-tâches suivent à l'identique. */
  start(list: FollowerStart[], animate: boolean) {
    this.stop();
    this.followers = new Map(list.map((f) => [f.id, { ...f, pos: { ...f.start }, vel: { x: 0, y: 0 } }]));
    this.delta = { x: 0, y: 0 };
    this.released = false;
    this.animate = animate;
    this.time = 0;
    this.last = null;
    this.still = false;
    this.running = this.followers.size > 0;
    if (this.running) this.schedule();
  }

  has(id: string): boolean { return this.running && this.followers.has(id); }

  /** Décalage de la tuile saisie depuis le début du glisser. */
  drag(delta: Vec) {
    if (delta.x !== this.delta.x || delta.y !== this.delta.y) this.still = false;
    this.delta = delta;
    if (!this.animate) this.frame(0);
  }

  /** Fin du glisser : les sous-tâches finissent de rejoindre leur place, puis tout s'arrête. */
  release(): Map<string, Vec> {
    this.released = true;
    if (!this.animate) this.finish();
    return this.targets();
  }

  targets(): Map<string, Vec> {
    const out = new Map<string, Vec>();
    for (const f of this.followers.values()) out.set(f.id, this.target(f));
    return out;
  }

  /** Arrêt immédiat, sans rien afficher de plus (rattachement, changement de carte). */
  stop() {
    if (this.raf && typeof cancelAnimationFrame === "function") cancelAnimationFrame(this.raf);
    this.raf = 0;
    if (this.running) { this.running = false; waves.clear(); }
  }

  private target(f: Follower): Vec { return { x: f.start.x + this.delta.x, y: f.start.y + this.delta.y }; }

  private schedule() {
    if (!this.animate || typeof requestAnimationFrame !== "function") return;
    this.raf = requestAnimationFrame((now) => {
      const dt = this.last === null ? 1 / 60 : (now - this.last) / 1000;
      this.last = now;
      if (this.frame(dt)) this.finish();
      else this.schedule();
    });
  }

  /** Une image : avance les ressorts, met à jour les ondulations. Vrai quand tout est en place. */
  frame(dt: number): boolean {
    this.time += dt;
    let calm = true;
    const positions = new Map<string, Vec>();
    for (const f of this.followers.values()) {
      const tg = this.target(f);
      if (this.animate) springStep(f.pos, f.vel, tg, f.depth, dt);
      else { f.pos = tg; f.vel = { x: 0, y: 0 }; }
      const lag = Math.hypot(tg.x - f.pos.x, tg.y - f.pos.y), speed = Math.hypot(f.vel.x, f.vel.y);
      if (lag > 0.4 || speed > 6) calm = false;
      if (this.animate) waves.set(f.id, { amp: amplitude(lag, speed), phase: this.time * 9 - f.depth * 0.9 });
      positions.set(f.id, { ...f.pos });
    }
    // Souris immobile et grappe en place : rien à redessiner, la carte reste au repos.
    if (calm && this.still && !this.released) return false;
    this.still = calm;
    if (calm) waves.clear();
    this.onFrame(positions);
    return this.released && calm;
  }

  private finish() {
    for (const f of this.followers.values()) { f.pos = this.target(f); f.vel = { x: 0, y: 0 }; }
    this.raf = 0;
    this.running = false;
    waves.clear();
    this.onFrame(this.targets());
    this.onEnd();
  }
}

// --- Dessin des liens -----------------------------------------------------------------------

const SAMPLES = 28;

/** Points du lien en escalier (comme le lien habituel) : à droite, en travers, puis à gauche. */
function stairs(sx: number, sy: number, tx: number, ty: number): Vec[] {
  const mx = (sx + tx) / 2;
  return [{ x: sx, y: sy }, { x: mx, y: sy }, { x: mx, y: ty }, { x: tx, y: ty }];
}

function along(points: Vec[], u: number): Vec {
  const lens = points.slice(1).map((p, i) => Math.hypot(p.x - points[i].x, p.y - points[i].y));
  const total = lens.reduce((a, b) => a + b, 0);
  if (total === 0) return { ...points[0] };
  let d = u * total;
  for (let i = 0; i < lens.length; i++) {
    if (d <= lens[i] || i === lens.length - 1) {
      const r = lens[i] ? Math.min(1, d / lens[i]) : 0;
      return { x: points[i].x + (points[i + 1].x - points[i].x) * r, y: points[i].y + (points[i + 1].y - points[i].y) * r };
    }
    d -= lens[i];
  }
  return { ...points[points.length - 1] };
}

function bezier(sx: number, sy: number, tx: number, ty: number, u: number): Vec {
  const dx = Math.max(40, Math.abs(tx - sx) / 2);
  const c1 = { x: sx + dx, y: sy }, c2 = { x: tx - dx, y: ty };
  const a = 1 - u;
  return {
    x: a * a * a * sx + 3 * a * a * u * c1.x + 3 * a * u * u * c2.x + u * u * u * tx,
    y: a * a * a * sy + 3 * a * a * u * c1.y + 3 * a * u * u * c2.y + u * u * u * ty,
  };
}

/**
 * Lien qui ondule comme un tentacule. Plus l'amplitude est forte, plus le lien s'arrondit et
 * se tortille ; à zéro, il retombe sur l'escalier habituel, sans saut visible à l'arrêt.
 */
export function tentaclePath(sx: number, sy: number, tx: number, ty: number, wave: Wave): string {
  const steps = stairs(sx, sy, tx, ty);
  const soft = Math.min(1, wave.amp / 6);
  const len = Math.hypot(tx - sx, ty - sy) || 1;
  const nx = -(ty - sy) / len, ny = (tx - sx) / len;
  const pts: Vec[] = [];
  for (let i = 0; i <= SAMPLES; i++) {
    const u = i / SAMPLES;
    const a = along(steps, u), b = bezier(sx, sy, tx, ty, u);
    // Enveloppe nulle aux deux bouts : le lien reste accroché aux poignées.
    const off = wave.amp * Math.sin(Math.PI * u) * Math.sin(2 * Math.PI * 1.5 * u - wave.phase);
    pts.push({ x: a.x + (b.x - a.x) * soft + nx * off, y: a.y + (b.y - a.y) * soft + ny * off });
  }
  const f = (n: number) => Math.round(n * 10) / 10;
  let d = `M${f(pts[0].x)},${f(pts[0].y)}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const m = { x: (pts[i].x + pts[i + 1].x) / 2, y: (pts[i].y + pts[i + 1].y) / 2 };
    d += ` Q${f(pts[i].x)},${f(pts[i].y)} ${f(m.x)},${f(m.y)}`;
  }
  const end = pts[pts.length - 1];
  return `${d} L${f(end.x)},${f(end.y)}`;
}

/**
 * Sous-tâches qui suivent les tuiles saisies, avec leur niveau sous la plus proche d'entre elles.
 * Une sous-tâche elle-même saisie (sélection multiple) n'est pas une suiveuse.
 */
export function followersOf(grabbed: string[], parents: Map<string, string | null>): Map<string, number> {
  const roots = new Set(grabbed);
  const out = new Map<string, number>();
  for (const id of parents.keys()) {
    if (roots.has(id)) continue;
    let depth = 0, cur: string | null | undefined = id;
    const seen = new Set<string>();
    while (cur && !roots.has(cur) && !seen.has(cur)) { seen.add(cur); cur = parents.get(cur); depth++; }
    if (cur && roots.has(cur)) out.set(id, depth);
  }
  return out;
}
