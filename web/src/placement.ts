// Où poser une petite fenêtre accrochée à un bouton (menu, aide, notifications, couleur…)
// pour qu'elle reste entière à l'écran, même quand le bouton est collé à un bord.
//
// Règle : sous le bouton si ça tient, sinon au-dessus, sinon du côté où il y a le plus de place
// avec une hauteur bornée (le contenu défile). En largeur, on part de l'alignement demandé
// puis on ramène la fenêtre entre les deux marges. Fonction pure, testée dans tests/infobulles.

export type Rect = { top: number; left: number; right: number; bottom: number };
export type Placement = { top: number; left: number; maxHeight: number; maxWidth: number; side: "below" | "above" };

export const GAP = 4, MARGIN = 8;

export function placeNear(
  anchor: Rect, size: { width: number; height: number }, view: { width: number; height: number },
  align: "start" | "end" = "start", gap = GAP, margin = MARGIN,
): Placement {
  const maxWidth = Math.max(0, view.width - 2 * margin);
  const w = Math.min(size.width, maxWidth);
  const below = view.height - margin - (anchor.bottom + gap);
  const above = anchor.top - gap - margin;

  let side: Placement["side"], top: number, maxHeight: number;
  if (size.height <= below) { side = "below"; top = anchor.bottom + gap; maxHeight = below; }
  else if (size.height <= above) { side = "above"; top = anchor.top - gap - size.height; maxHeight = above; }
  else if (below >= above) { side = "below"; top = anchor.bottom + gap; maxHeight = Math.max(0, below); }
  else { side = "above"; maxHeight = Math.max(0, above); top = margin; }

  const want = align === "end" ? anchor.right - w : anchor.left;
  const left = Math.max(margin, Math.min(want, view.width - margin - w));
  return { top: Math.round(top), left: Math.round(left), maxHeight: Math.floor(maxHeight), maxWidth: Math.floor(maxWidth), side };
}
