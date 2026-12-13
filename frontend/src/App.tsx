import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AppLayout } from "@/components/layout/AppLayout";
import { WorkspaceProvider } from "@/context/WorkspaceContext";
import { AiMarketReportPage } from "@/pages/AiMarketReportPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { JobDiscoveryPage } from "@/pages/JobDiscoveryPage";
import { MarketIntelligencePage } from "@/pages/MarketIntelligencePage";
import { SalaryInsightsPage } from "@/pages/SalaryInsightsPage";
import { SavedSearchesPage } from "@/pages/SavedSearchesPage";
import { SettingsPage } from "@/pages/SettingsPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <WorkspaceProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/jobs" element={<JobDiscoveryPage />} />
              <Route path="/intelligence" element={<MarketIntelligencePage />} />
              <Route path="/salary" element={<SalaryInsightsPage />} />
              <Route path="/report" element={<AiMarketReportPage />} />
              <Route path="/saved" element={<SavedSearchesPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </WorkspaceProvider>
    </QueryClientProvider>
  );
}

export default App;

