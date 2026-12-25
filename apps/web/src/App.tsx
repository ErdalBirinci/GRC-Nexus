import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "./app/AppShell";
import { ErrorBoundary } from "./app/ErrorBoundary";
import { QueryProvider } from "./app/QueryProvider";
import { ThemeProvider } from "./app/ThemeProvider";
import { AcceptInvitationPage } from "./pages/AcceptInvitationPage";
import { ControlsPage } from "./pages/ControlsPage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { OverviewPage } from "./pages/OverviewPage";
import { AdministrationLayout } from "./pages/administration/AdministrationLayout";
import { AuditEventsPage } from "./pages/administration/AuditEventsPage";
import { InvitationsPage } from "./pages/administration/InvitationsPage";
import { MembershipsPage } from "./pages/administration/MembershipsPage";
import { RolesPage } from "./pages/administration/RolesPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<OverviewPage />} />
        <Route path="controls" element={<ControlsPage />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="invitations/accept" element={<AcceptInvitationPage />} />
        <Route path="administration" element={<AdministrationLayout />}>
          <Route index element={<Navigate to="memberships" replace />} />
          <Route path="memberships" element={<MembershipsPage />} />
          <Route path="invitations" element={<InvitationsPage />} />
          <Route path="roles" element={<RolesPage />} />
          <Route path="audit-events" element={<AuditEventsPage />} />
        </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <ThemeProvider>
        <QueryProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </QueryProvider>
      </ThemeProvider>
    </ErrorBoundary>
  );
}
