import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { FlareFeedPage } from "./features/flare-feed/FlareFeedPage";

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
        <Route path="/expeditions" element={<div className="p-6 text-sm text-slate-300">Expeditions</div>} />
        <Route path="/territories" element={<div className="p-6 text-sm text-slate-300">Territories</div>} />
        <Route path="/dossier" element={<div className="p-6 text-sm text-slate-300">Dossier</div>} />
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
