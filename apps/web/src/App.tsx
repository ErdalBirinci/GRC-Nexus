import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "./app/AppShell";
import { ErrorBoundary } from "./app/ErrorBoundary";
import { QueryProvider } from "./app/QueryProvider";
import { ThemeProvider } from "./app/ThemeProvider";
import { I18nProvider } from "./i18n/I18nProvider";
import { AcceptInvitationPage } from "./pages/AcceptInvitationPage";
import { ActionsPage } from "./pages/ActionsPage";
import { AiDraftsPage } from "./pages/AiDraftsPage";
import { AssetsPage } from "./pages/AssetsPage";
import { AutomationPage } from "./pages/AutomationPage";
import { AuditsPage } from "./pages/AuditsPage";
import { CompliancePage } from "./pages/CompliancePage";
import { ControlsPage } from "./pages/ControlsPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { EvidencePage } from "./pages/EvidencePage";
import { GovernancePage } from "./pages/GovernancePage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { LoginPage } from "./pages/LoginPage";
import { MyWorkPage } from "./pages/MyWorkPage";
import { NotificationsPage } from "./pages/NotificationsPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PrivacyPage } from "./pages/PrivacyPage";
import { ProfilePage } from "./pages/ProfilePage";
import { RemediationPage } from "./pages/RemediationPage";
import { ReportsPage } from "./pages/ReportsPage";
import { RisksPage } from "./pages/RisksPage";
import { SearchPage } from "./pages/SearchPage";
import { VendorsPage } from "./pages/VendorsPage";
import { AdministrationLayout } from "./pages/administration/AdministrationLayout";
import { AuditEventsPage } from "./pages/administration/AuditEventsPage";
import { FailedAddressesPage } from "./pages/administration/FailedAddressesPage";
import { InvitationsPage } from "./pages/administration/InvitationsPage";
import { MembershipsPage } from "./pages/administration/MembershipsPage";
import { RolesPage } from "./pages/administration/RolesPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<OverviewPage />} />
        <Route path="my-work" element={<MyWorkPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="controls" element={<ControlsPage />} />
        <Route path="compliance" element={<CompliancePage />} />
        <Route path="risks" element={<RisksPage />} />
        <Route path="evidence" element={<EvidencePage />} />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="integrations" element={<IntegrationsPage />} />
        <Route path="privacy" element={<PrivacyPage />} />
        <Route path="automations" element={<AutomationPage />} />
        <Route path="governance" element={<GovernancePage />} />
        <Route path="remediation" element={<RemediationPage />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="audits" element={<AuditsPage />} />
        <Route path="actions" element={<ActionsPage />} />
        <Route path="assets" element={<AssetsPage />} />
        <Route path="vendors" element={<VendorsPage />} />
        <Route path="notifications" element={<NotificationsPage />} />
        <Route path="ai" element={<AiDraftsPage />} />
        <Route path="profile" element={<ProfilePage />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="invitations/accept" element={<AcceptInvitationPage />} />
        <Route path="administration" element={<AdministrationLayout />}>
          <Route index element={<Navigate to="memberships" replace />} />
          <Route path="memberships" element={<MembershipsPage />} />
          <Route path="invitations" element={<InvitationsPage />} />
          <Route path="failed-addresses" element={<FailedAddressesPage />} />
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
        <I18nProvider>
          <QueryProvider>
            <BrowserRouter>
              <AppRoutes />
            </BrowserRouter>
          </QueryProvider>
        </I18nProvider>
      </ThemeProvider>
    </ErrorBoundary>
  );
}
