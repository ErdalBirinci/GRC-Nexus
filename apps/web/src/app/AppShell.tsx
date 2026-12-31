import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { ThemeToggle } from "../components/ThemeToggle";
import { LanguageToggle } from "../i18n/LanguageToggle";
import type { MessageKey } from "../i18n/messages";
import { useI18n } from "../i18n/useI18n";
import { cn } from "../lib/cn";
import { useAuthSession } from "./useAuthSession";
import { useLogout } from "./useLogout";

const MOBILE_LAYOUT_QUERY = "(max-width: 960px)";

const administrationLinks = [
  { to: "/administration/memberships", labelKey: "navMemberships" },
  { to: "/administration/invitations", labelKey: "navInvitations" },
  { to: "/administration/failed-addresses", labelKey: "navFailedAddresses" },
  { to: "/administration/roles", labelKey: "navRoles" },
  { to: "/administration/audit-events", labelKey: "navAuditEvents" },
] as const satisfies ReadonlyArray<{ to: string; labelKey: MessageKey }>;

function pageLabelForPath(pathname: string, t: (key: MessageKey) => string): string {
  if (pathname.startsWith("/my-work")) {
    return t("navMyWork");
  }
  if (pathname.startsWith("/reports")) {
    return t("navReports");
  }
  if (pathname.startsWith("/controls")) {
    return t("navControls");
  }
  if (pathname.startsWith("/risks")) {
    return t("navRisks");
  }
  if (pathname.startsWith("/evidence")) {
    return t("navEvidence");
  }
  if (pathname.startsWith("/documents")) {
    return t("navDocuments");
  }
  if (pathname.startsWith("/integrations")) {
    return t("pageIntegrationHub");
  }
  if (pathname.startsWith("/privacy")) {
    return t("pagePrivacyOperations");
  }
  if (pathname.startsWith("/automations")) {
    return t("pageAutomationEngine");
  }
  if (pathname.startsWith("/governance")) {
    return t("navGovernance");
  }
  if (pathname.startsWith("/remediation")) {
    return t("pageRemediationSla");
  }
  if (pathname.startsWith("/search")) {
    return t("navSearch");
  }
  if (pathname.startsWith("/audits")) {
    return t("navAudits");
  }
  if (pathname.startsWith("/actions")) {
    return t("navActions");
  }
  if (pathname.startsWith("/assets")) {
    return t("navAssets");
  }
  if (pathname.startsWith("/vendors")) {
    return t("navVendors");
  }
  if (pathname.startsWith("/notifications")) {
    return t("navNotifications");
  }
  if (pathname.startsWith("/ai")) {
    return t("navAi");
  }
  if (pathname.startsWith("/profile")) {
    return t("navProfile");
  }
  if (pathname.startsWith("/administration/memberships")) {
    return t("navMemberships");
  }
  if (pathname.startsWith("/administration/invitations")) {
    return t("navInvitations");
  }
  if (pathname.startsWith("/administration/failed-addresses")) {
    return t("navFailedAddresses");
  }
  if (pathname === "/invitations/accept") {
    return t("acceptInvitation");
  }
  if (pathname.startsWith("/administration/roles")) {
    return t("navRoles");
  }
  if (pathname.startsWith("/administration/audit-events")) {
    return t("navAuditEvents");
  }
  if (pathname.startsWith("/administration")) {
    return t("administration");
  }
  if (pathname === "/login") {
    return t("signIn");
  }
  return t("pageOverview");
}

function subscribeToMobileLayout(onChange: () => void): () => void {
  if (typeof window.matchMedia !== "function") {
    return () => undefined;
  }
  const media = window.matchMedia(MOBILE_LAYOUT_QUERY);
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

function getIsMobileLayout(): boolean {
  return typeof window.matchMedia !== "function" || window.matchMedia(MOBILE_LAYOUT_QUERY).matches;
}

function BrandMark() {
  return (
    <svg
      className="brand-mark"
      viewBox="0 0 40 40"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="2.5" y="2.5" width="35" height="35" rx="10" fill="currentColor" opacity="0.12" />
      <path
        d="M20 7.5 31 12v7.6c0 6.4-4.4 11.2-11 13.4-6.6-2.2-11-7-11-13.4V12L20 7.5Z"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      <path
        d="m15.5 20.2 3.1 3.1 6.1-6.2"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function OverviewIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </svg>
  );
}

function MyWorkIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <circle cx="9" cy="8" r="3" />
      <path d="M3.5 19c.6-3 2.8-4.5 5.5-4.5s4.9 1.5 5.5 4.5" />
      <path d="m15.5 14 1.8 1.8 3.2-3.3" />
    </svg>
  );
}

function ReportsIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 20V4h16v16H4Z" />
      <path d="M8 16v-5M12 16V8M16 16v-3" />
    </svg>
  );
}

function ControlsIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M12 3.5 19 6v5.3c0 4.2-2.8 7.4-7 9.2-4.2-1.8-7-5-7-9.2V6l7-2.5Z" />
      <path d="M8.5 9.5h7M8.5 13h7M8.5 16.5h4" />
    </svg>
  );
}

function RisksIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M12 3.5 21 19.5H3L12 3.5Z" />
      <path d="M12 9.5v4.5M12 16.8v.2" />
    </svg>
  );
}

function EvidenceIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M6 3.5h8l4 4V20.5H6V3.5Z" />
      <path d="M14 3.5v4h4M9 12h6M9 15.5h6" />
    </svg>
  );
}

function DocumentsIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M3.5 7.5h6l2 2h9v9.5a1.5 1.5 0 0 1-1.5 1.5h-14a1.5 1.5 0 0 1-1.5-1.5V9a1.5 1.5 0 0 1 1.5-1.5Z" />
      <path d="M8.5 13.5h7M8.5 17h4.5" />
    </svg>
  );
}

function AuditsIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="5" y="4.5" width="14" height="16" rx="2" />
      <path d="M9 4.5V3.5h6v1M9 10h6M9 13.5h6M9 17h3.5" />
    </svg>
  );
}

function ActionsIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="4" y="4" width="16" height="16" rx="2.5" />
      <path d="m8 12.3 2.6 2.7 5.4-5.5" />
    </svg>
  );
}

function MembersIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <circle cx="9" cy="8" r="3" />
      <path d="M3.5 19c.6-3 2.8-4.5 5.5-4.5s4.9 1.5 5.5 4.5" />
      <path d="M16 5.5a3 3 0 0 1 0 5.8M17.5 14.8c1.7.5 2.8 1.9 3 4.2" />
    </svg>
  );
}

function InvitationsIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="3.5" y="5.5" width="17" height="13" rx="2" />
      <path d="m4 7 8 6 8-6" />
      <path d="M17 16.5h4M19 14.5v4" />
    </svg>
  );
}

function FailedAddressesIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="3.5" y="5.5" width="17" height="13" rx="2" />
      <path d="m4 7 8 6 8-6" />
      <path d="M15.5 14.5h2.5M16.75 13.25v2.5" />
    </svg>
  );
}

function RolesIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M12 3.5 19 6v5.3c0 4.2-2.8 7.4-7 9.2-4.2-1.8-7-5-7-9.2V6l7-2.5Z" />
      <path d="m9 12 2.1 2.1 4-4" />
    </svg>
  );
}

function AuditIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M6 3.5h9l3 3V20.5H6V3.5Z" />
      <path d="M14.5 3.5v3.5H18M9 11h6M9 14.5h6M9 18h4" />
    </svg>
  );
}

const administrationIcons = {
  "/administration/memberships": MembersIcon,
  "/administration/invitations": InvitationsIcon,
  "/administration/failed-addresses": FailedAddressesIcon,
  "/administration/roles": RolesIcon,
  "/administration/audit-events": AuditIcon,
} as const;

function ModuleIcon({
  kind,
}: {
  kind: "assets" | "vendors" | "notifications" | "ai" | "integrations" | "privacy" | "automations";
}) {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {kind === "assets" ? (
        <>
          <path d="M4 7.5 12 4l8 3.5v9L12 20l-8-3.5v-9Z" />
          <path d="M4 7.5 12 11l8-3.5M12 11v9" />
        </>
      ) : kind === "vendors" ? (
        <>
          <path d="M4 20V6l8-3 8 3v14H4Z" />
          <path d="M9 20v-5h6v5M8 9h2M14 9h2M8 12.5h2M14 12.5h2" />
        </>
      ) : kind === "notifications" ? (
        <>
          <path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2H4.5l1.5-2Z" />
          <path d="M10 20.5h4" />
        </>
      ) : kind === "integrations" ? (
        <>
          <path d="M9.5 14.5 14.5 9.5" />
          <path d="M7 12.5 5.5 14a3.5 3.5 0 0 0 5 5l1.5-1.5M17 11.5 18.5 10a3.5 3.5 0 0 0-5-5L12 6.5" />
        </>
      ) : kind === "privacy" ? (
        <>
          <path d="M12 3.5 5.5 6v5.5c0 4.2 2.8 7.5 6.5 9 3.7-1.5 6.5-4.8 6.5-9V6L12 3.5Z" />
          <path d="M9.5 12l1.8 1.8 3.4-3.6" />
        </>
      ) : kind === "automations" ? (
        <>
          <path d="M5 7h5l3 5h6" />
          <path d="M3.5 7a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0ZM17.5 12a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0ZM14.5 17h-5l-3-5" />
          <path d="M17 18.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0Z" />
        </>
      ) : (
        <>
          <path d="M12 3.5 13.7 9l5.3 1.8-5.3 1.8L12 18l-1.7-5.4L5 10.8 10.3 9 12 3.5Z" />
          <path d="M18.5 16.5v3M17 18h3" />
        </>
      )}
    </svg>
  );
}

function MenuIcon({ open }: { open: boolean }) {
  return (
    <svg
      width="19"
      height="19"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      aria-hidden="true"
      focusable="false"
    >
      {open ? <path d="M6 6l12 12M18 6 6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
    </svg>
  );
}

export function AppShell() {
  const location = useLocation();
  const { t } = useI18n();
  const { data: session, unauthenticated } = useAuthSession();
  const { logout, isPending: signingOut, error: logoutError, reset: resetLogout } = useLogout();
  const isLoginPage = location.pathname === "/login";
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const isMobileLayout = useSyncExternalStore(subscribeToMobileLayout, getIsMobileLayout);
  const drawerOpen = menuOpen && isMobileLayout;

  useEffect(() => {
    if (!drawerOpen) {
      return;
    }

    const sidebar = sidebarRef.current;
    const menuButton = menuButtonRef.current;
    const firstLink = sidebar?.querySelector<HTMLElement>("a");
    firstLink?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      if (menuButton && document.contains(menuButton)) {
        menuButton.focus();
      }
    };
  }, [drawerOpen]);

  useEffect(() => {
    if (!menuOpen || typeof window.matchMedia !== "function") {
      return;
    }

    const media = window.matchMedia(MOBILE_LAYOUT_QUERY);
    const closeOnDesktop = (event: MediaQueryListEvent) => {
      if (!event.matches) {
        setMenuOpen(false);
      }
    };
    media.addEventListener("change", closeOnDesktop);
    return () => media.removeEventListener("change", closeOnDesktop);
  }, [menuOpen]);

  const closeMenu = () => setMenuOpen(false);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content" inert={drawerOpen ? true : undefined}>
        {t("skipToContent")}
      </a>

      <aside
        ref={sidebarRef}
        id="primary-navigation"
        className={cn("sidebar", drawerOpen && "is-open")}
        aria-label={t("primaryNavigation")}
      >
        <div className="sidebar-brand">
          <BrandMark />
          <div>
            <p className="brand-name">{t("appName")}</p>
            <p className="brand-subtitle">{t("appSubtitle")}</p>
          </div>
        </div>

        <nav className="sidebar-nav" aria-label={t("primaryNavigation")}>
          <p className="nav-section-label">{t("workspace")}</p>
          <ul className="nav-list">
            <li>
              <NavLink
                to="/"
                end
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <OverviewIcon />
                </span>
                <span>{t("navOverview")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/my-work"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <MyWorkIcon />
                </span>
                <span>{t("navMyWork")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/reports"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ReportsIcon />
                </span>
                <span>{t("navReports")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/controls"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ControlsIcon />
                </span>
                <span>{t("navControls")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/compliance"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ControlsIcon />
                </span>
                <span>{t("navCompliance")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/risks"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <RisksIcon />
                </span>
                <span>{t("navRisks")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/evidence"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <EvidenceIcon />
                </span>
                <span>{t("navEvidence")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/documents"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <DocumentsIcon />
                </span>
                <span>{t("navDocuments")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/integrations"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ModuleIcon kind="integrations" />
                </span>
                <span>{t("navIntegrations")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/privacy"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ModuleIcon kind="privacy" />
                </span>
                <span>{t("navPrivacy")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/automations"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ModuleIcon kind="automations" />
                </span>
                <span>{t("navAutomations")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/governance"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <AuditsIcon />
                </span>
                <span>{t("navGovernance")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/remediation"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ActionsIcon />
                </span>
                <span>{t("navRemediation")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/search"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ReportsIcon />
                </span>
                <span>{t("navSearch")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/audits"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <AuditsIcon />
                </span>
                <span>{t("navAudits")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/actions"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ActionsIcon />
                </span>
                <span>{t("navActions")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/assets"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ModuleIcon kind="assets" />
                </span>
                <span>{t("navAssets")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/vendors"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ModuleIcon kind="vendors" />
                </span>
                <span>{t("navVendors")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/notifications"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ModuleIcon kind="notifications" />
                </span>
                <span>{t("navNotifications")}</span>
              </NavLink>
            </li>
            <li>
              <NavLink
                to="/ai"
                className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                onClick={closeMenu}
              >
                <span className="nav-icon">
                  <ModuleIcon kind="ai" />
                </span>
                <span>{t("navAi")}</span>
              </NavLink>
            </li>
          </ul>

          <p className="nav-section-label nav-section-spaced">{t("administration")}</p>
          <ul className="nav-list" aria-label={t("administration")}>
            {administrationLinks.map((link) => {
              const Icon = administrationIcons[link.to];
              return (
                <li key={link.to}>
                  <NavLink
                    to={link.to}
                    className={({ isActive }) => cn("nav-link", isActive && "is-active")}
                    onClick={closeMenu}
                  >
                    <span className="nav-icon">
                      <Icon />
                    </span>
                    <span>{t(link.labelKey)}</span>
                  </NavLink>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="sidebar-footer">
          <p className="sidebar-footer-title">{t("releaseCandidate")}</p>
          <p className="sidebar-footer-text">{t("syntheticDataNotice")}</p>
        </div>
      </aside>

      {drawerOpen ? (
        <button
          type="button"
          className="sidebar-scrim"
          aria-label={t("closeNavigationOverlay")}
          tabIndex={-1}
          onClick={closeMenu}
        />
      ) : null}

      <div className="shell-column" inert={drawerOpen ? true : undefined}>
        <header className="topbar">
          <div className="topbar-left">
            <button
              ref={menuButtonRef}
              type="button"
              className="menu-button"
              aria-controls="primary-navigation"
              aria-expanded={drawerOpen}
              aria-label={drawerOpen ? t("closeNavigation") : t("openNavigation")}
              onClick={() => setMenuOpen((open) => !open)}
            >
              <MenuIcon open={drawerOpen} />
            </button>
            <div className="topbar-context">
              <span className="topbar-eyebrow">GRC Nexus</span>
              <span className="topbar-separator" aria-hidden="true">
                /
              </span>
              <span className="topbar-page">{pageLabelForPath(location.pathname, t)}</span>
            </div>
          </div>
          <div className="topbar-actions">
            {!isLoginPage && session ? (
              <>
                <Link className="topbar-user" to="/profile" title={session.user.email}>
                  {session.user.display_name}
                </Link>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={signingOut || !session.csrf_token}
                  onClick={() => logout(session.csrf_token)}
                >
                  {signingOut ? t("signingOut") : t("signOut")}
                </Button>
              </>
            ) : null}
            {!isLoginPage && !session && unauthenticated ? (
              <Link className="btn btn-secondary btn-sm" to="/login">
                {t("signIn")}
              </Link>
            ) : null}
            <LanguageToggle />
            <ThemeToggle />
          </div>
        </header>

        {logoutError ? (
          <div className="shell-notice">
            <ApiErrorAlert title={t("signOutFailed")} error={logoutError} />
            <Button variant="secondary" size="sm" onClick={resetLogout}>
              {t("dismiss")}
            </Button>
          </div>
        ) : null}

        <main id="main-content" className="main-content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
