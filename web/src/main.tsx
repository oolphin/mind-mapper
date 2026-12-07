import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@xyflow/react/dist/style.css";
import "./fonts.css";
import "./styles.css";
import { App } from "./App";
import { bootTheme } from "./theme";

// Dernier thème connu appliqué tout de suite : pas d'éclair blanc en mode sombre au chargement.
bootTheme();

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 15_000 } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
