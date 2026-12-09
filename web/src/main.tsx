import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import "@xyflow/react/dist/style.css";
import "./fonts.css";
import "./styles.css";
import { App } from "./App";
import { Portal } from "./views/Portal";
import { useLang } from "./i18n";
import { bootTheme } from "./theme";

// Dernier thème connu appliqué tout de suite : pas d'éclair blanc en mode sombre au chargement.
bootTheme();

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 15_000 } } });

/** Au changement de langue : données relues dans la nouvelle langue (libellés, messages) et écran redessiné. */
function Localized() {
  const lang = useLang();
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    queryClient.invalidateQueries();
  }, [lang]);
  // Portail client : page à part, sans compte, ouverte par le lien remis au client.
  if (location.pathname === "/portail") return <Portal key={lang} />;
  return <App key={lang} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <Localized />
    </QueryClientProvider>
  </StrictMode>,
);
