import React from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useAuthStore } from "./store/auth";
import { useQuery } from "@tanstack/react-query";

import Login       from "./components/Login";
import Layout      from "./components/Layout";
import { ErrorBoundary } from "./components/ErrorBoundary";
import Dashboard   from "./tabs/Dashboard";
import RealTime    from "./tabs/RealTime";
import Alerts      from "./tabs/Alerts";
import RCA         from "./tabs/RCA";
import Prediction  from "./tabs/Prediction";
import UploadTab   from "./tabs/Upload";
import DataSources from "./tabs/DataSources";
import CellsTab    from "./tabs/Cells";
import CopilotTab  from "./tabs/Copilot";
import CellMap     from "./tabs/CellMap";
import AdminTab    from "./tabs/Admin";
import GrafanaTab  from "./tabs/Grafana";
import { getAlertStats } from "./api/client";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 30_000 },
  },
});

function ProtectedApp() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);

  const { data: stats } = useQuery({
    queryKey: ["alert-stats"],
    queryFn: () => getAlertStats(),
    refetchInterval: 30_000,
    enabled: isAuthenticated,
  });

  const s = stats as any;
  const criticalCount = s?.by_severity?.critical ?? 0;
  const majorCount    = s?.by_severity?.major    ?? 0;
  const totalAlerts   = criticalCount + majorCount;

  if (!isAuthenticated) return <Navigate to="/login" replace />;

  return (
    <Layout alertCount={totalAlerts}>
      <Routes>
        <Route path="/"             element={<ErrorBoundary><Dashboard /></ErrorBoundary>} />
        <Route path="/realtime"     element={<ErrorBoundary><RealTime /></ErrorBoundary>} />
        <Route path="/cells"        element={<ErrorBoundary><CellsTab /></ErrorBoundary>} />
        <Route path="/map"          element={<ErrorBoundary><CellMap /></ErrorBoundary>} />
        <Route path="/alerts"       element={<ErrorBoundary><Alerts /></ErrorBoundary>} />
        <Route path="/rca"          element={<ErrorBoundary><RCA /></ErrorBoundary>} />
        <Route path="/prediction"   element={<ErrorBoundary><Prediction /></ErrorBoundary>} />
        <Route path="/chat"         element={<Navigate to="/copilot" replace />} />
        <Route path="/copilot"      element={<ErrorBoundary><CopilotTab /></ErrorBoundary>} />
        <Route path="/upload"       element={<ErrorBoundary><UploadTab /></ErrorBoundary>} />
        <Route path="/data-sources" element={<ErrorBoundary><DataSources /></ErrorBoundary>} />
        <Route path="/admin"        element={<ErrorBoundary><AdminTab /></ErrorBoundary>} />
        <Route path="/grafana"      element={<ErrorBoundary><GrafanaTab /></ErrorBoundary>} />
        <Route path="*"             element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/*"     element={<ProtectedApp />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
