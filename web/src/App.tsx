import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { DossierPage } from "./features/dossier/DossierPage";
import { ExpeditionsPage } from "./features/expeditions/ExpeditionsPage";
import { FlareFeedPage } from "./features/flare-feed/FlareFeedPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { TerritoriesPage } from "./features/territories/TerritoriesPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: 1,
    },
  },
});

export function AppRoutes() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<FlareFeedPage />} />
        <Route path="/expeditions" element={<ExpeditionsPage />} />
        <Route path="/territories" element={<TerritoriesPage />} />
        <Route path="/dossier" element={<DossierPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
