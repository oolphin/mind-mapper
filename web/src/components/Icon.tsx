/**
 * Petites icônes au trait, dessinées ici pour ne rien charger d'extérieur (CSP stricte).
 * Elles prennent la couleur du texte. Le bouton qui les porte garde toujours un libellé
 * (aria-label et info-bulle), l'icône elle-même est décorative.
 */
const PATHS = {
  undo: "M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11",
  redo: "m15 14 5-5-5-5M20 9H9.5a5.5 5.5 0 0 0 0 11H13",
  route: "M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM18 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM6 15V9a3 3 0 0 1 3-3h7M18 9v6a3 3 0 0 1-3 3H8",
  expand: "M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7",
  collapse: "M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7",
  block: "M5 9 2 12l3 3M9 5l3-3 3 3M15 19l-3 3-3-3M19 9l3 3-3 3M2 12h20M12 2v20",
  tile: "M5 9 2 12l3 3M19 9l3 3-3 3M2 12h20M8 8h8v8H8z",
  tree: "M4 5h5v4H4zM15 3h5v4h-5zM15 10h5v4h-5zM15 17h5v4h-5zM9 7h3v12h3M12 12h3M12 5h3",
  trash: "M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6",
  comment: "M21 12a8 8 0 0 1-11.6 7.1L4 20l1.1-4.6A8 8 0 1 1 21 12Z",
  clip: "m21 11-8.5 8.5a5 5 0 0 1-7-7L14 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L15 7",
  send: "M22 2 11 13M22 2l-7 20-4-9-9-4 20-7Z",
  mail: "M3 5h18v14H3zM3 6l9 7 9-7",
  edit: "M4 20h4L19 9l-4-4L4 16v4ZM14 6l4 4",
  people: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  assign: "M15 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M8 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM19 8v6M16 11h6",
  help: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20ZM9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01",
  map: "M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2ZM9 4v14M15 6v14",
  panel: "M3 4h18v16H3zM14 4v16",
  width: "M3 4h18v16H3zM14 4v16M7 12h4M9 10l-2 2 2 2",
  full: "M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3",
  exitfull: "M8 3v3a2 2 0 0 1-2 2H3M21 8h-3a2 2 0 0 1-2-2V3M3 16h3a2 2 0 0 1 2 2v3M16 21v-3a2 2 0 0 1 2-2h3",
  more: "M6 9l6 6 6-6",
  list: "M9 6h12M9 12h12M9 18h12M4 6h.01M4 12h.01M4 18h.01",
  board: "M3 4h5v16H3zM10 4h5v10h-5zM17 4h4v13h-4z",
  calendar: "M3 5h18v16H3zM3 10h18M8 3v4M16 3v4",
  timeline: "M4 6h9M8 12h12M6 18h8",
  diagram: "M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4",
  mytasks: "m9 11 3 3 8-8M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9",
  plus: "M12 5v14M5 12h14",
  check: "m5 12.5 4.5 4.5L19 7.5",
  caret: "m9 6 6 6-6 6",
  user: "M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z",
  subtasks: "M5 4v10a3 3 0 0 0 3 3h5M5 8h8M17 8a2 2 0 1 0 0 .01M17 17a2 2 0 1 0 0 .01",
  sort: "M7 4v16M3 8l4-4 4 4M17 20V4M13 16l4 4 4-4",
  group: "M3 4h18v6H3zM3 14h18v6H3z",
  columns: "M3 4h18v16H3zM9 4v16M15 4v16",
  filter: "M3 5h18M6 12h12M10 19h4",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16ZM21 21l-4.3-4.3",
  dots: "M5 12h.01M12 12h.01M19 12h.01",
  flag: "M5 21V4h11l-2 4 2 4H5",
  home: "M3 11 12 3l9 8M5 9.5V21h5v-6h4v6h5V9.5",
  widgets: "M3 3h8v8H3zM13 3h8v8h-8zM3 13h8v8H3zM17 13v8M13 17h8",
  note: "M5 3h10l4 4v14H5zM14 3v5h5M8 12h8M8 16h6",
  treegrid: "M3 4h18M3 10h18M3 16h18M3 4v16M8 10v10M12 16h-4",
  load: "M3 21h18M6 17v-5M11 17V7M16 17v-8M20 17v-3",
  folder: "M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z",
  links: "M9 17H7A5 5 0 0 1 7 7h2M15 7h2a5 5 0 0 1 0 10h-2M8 12h8",
  grip: "M9 5h.01M9 12h.01M9 19h.01M15 5h.01M15 12h.01M15 19h.01",
  arrowup: "M12 19V5M5 12l7-7 7 7",
  arrowdown: "M12 5v14M19 12l-7 7-7-7",
  indent: "M3 6h18M9 12h12M3 18h18M3 9l3 3-3 3",
  outdent: "M3 6h18M9 12h12M3 18h18M6 9l-3 3 3 3",
  logout: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
  download: "M12 3v12M7 10l5 5 5-5M5 21h14",
  sheet: "M4 3h16v18H4zM4 9h16M4 15h16M10 3v18",
  slides: "M3 4h18v12H3zM12 16v4M8 20h8",
  pdf: "M6 2h9l5 5v15H6zM14 2v6h6M9 13h6M9 17h4",
  seal: "M12 2.5l2.3 1.9 3-.3.9 2.9 2.6 1.5-1.1 2.8 1.1 2.8-2.6 1.5-.9 2.9-3-.3L12 21.5l-2.3-1.9-3 .3-.9-2.9-2.6-1.5 1.1-2.8-1.1-2.8 2.6-1.5.9-2.9 3 .3zM8.5 12l2.4 2.4 4.6-4.8",
  pen: "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z",
  eraser: "M20 20H9l-5-5a2 2 0 0 1 0-2.8L13.2 3a2 2 0 0 1 2.8 0L21 8a2 2 0 0 1 0 2.8L11 20M7.5 9.5l7 7",
  hand: "M18 11V6a2 2 0 0 0-4 0v5M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8a8 8 0 0 0 16 0v-3a2 2 0 0 0-4 0",
  magic: "M12 3l1.8 4.7 4.7 1.8-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8ZM19 15l.8 2.2 2.2.8-2.2.8L19 21l-.8-2.2-2.2-.8 2.2-.8Z",
  learn: "M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5v14ZM20 17v4H6.5",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg className="ico" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={PATHS[name]} />
    </svg>
  );
}
