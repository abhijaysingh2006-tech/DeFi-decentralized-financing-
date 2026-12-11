import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AlarmProvider } from "./hooks/useAlarm";
import { DataModeProvider } from "./hooks/useDataMode";
import { UserModeProvider } from "./hooks/useUserMode";
import { AlertsPage } from "./pages/AlertsPage";
import { CascadeSimulatorPage } from "./pages/CascadeSimulatorPage";
import { CopilotPage } from "./pages/CopilotPage";
import { LearnPage } from "./pages/LearnPage";
import { OracleMonitorPage } from "./pages/OracleMonitorPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ProtocolDetailPage } from "./pages/ProtocolDetailPage";
import { SettingsPage } from "./pages/SettingsPage";
import { StatusPage } from "./pages/StatusPage";
import { WalletInspectorPage } from "./pages/WalletInspectorPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 3000,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <DataModeProvider>
        <AlarmProvider>
          <UserModeProvider>
            <BrowserRouter>
              <Layout>
                <Routes>
                  <Route path="/" element={<OverviewPage />} />
                  <Route path="/protocols/:id" element={<ProtocolDetailPage />} />
                  <Route path="/wallets/:chain/:protocol/:wallet" element={<WalletInspectorPage />} />
                  <Route path="/simulator" element={<CascadeSimulatorPage />} />
                  <Route path="/oracles" element={<OracleMonitorPage />} />
                  <Route path="/alerts" element={<AlertsPage />} />
                  <Route path="/learn" element={<LearnPage />} />
                  <Route path="/copilot" element={<CopilotPage />} />
                  <Route path="/status" element={<StatusPage />} />
                  <Route path="/settings" element={<SettingsPage />} />
                </Routes>
              </Layout>
            </BrowserRouter>
          </UserModeProvider>
        </AlarmProvider>
      </DataModeProvider>
    </QueryClientProvider>
  );
}

export default App;
