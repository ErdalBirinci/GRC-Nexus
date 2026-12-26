# GRC Nexus — Accessibility Review

**Review date:** 2026-12-26  
**Target:** WCAG 2.2 Level AA for the web workspace  
**Scope:** React web application (`/reports`, `/my-work`, `/controls`, `/assets`, `/vendors`,
`/notifications`, `/ai`, `/profile`, `/governance`, `/remediation`, `/search`, core register routes
and the shared application shell) in the local build with synthetic data.

## Status

This is a baseline review for the release candidate, not a formal third-party audit or a
certification. Automated checks and targeted keyboard checks pass. Screen-reader testing with
assistive technology users, manual contrast measurement of every component state and a formal
accessibility conformance audit remain outstanding. See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Implemented controls

| Area | Control |
| --- | --- |
| Landmarks and headings | The shell exposes a primary navigation landmark, workspace navigation and a `main` landmark. Each page has one level-one heading and labelled sections. |
| Skip link | “Skip to main content” is the first tab stop and moves focus to `#main-content`. |
| Keyboard navigation | Mobile navigation opens from a labelled button, traps focus behaviour through inert background content, closes with Escape and returns focus to the open button. |
| Focus visibility | Interactive controls use a visible focus style and native controls for buttons, links, inputs and selects. |
| Forms | Inputs and selects have associated labels; validation and API failures appear in alerts with request IDs where available. |
| Tables | Register tables use header cells and are placed in horizontally scrollable containers so narrow screens do not force page-level overflow. |
| Responsive layout | The release-candidate smoke test checks that `/reports`, `/my-work`, `/controls`, `/governance`, `/remediation`, `/search` and the core register routes do not overflow horizontally at 1440 px or 390 px. |
| Motion and themes | Light and dark themes are available; the theme toggle has a clear accessible name. |
| Data visualisation fallback | Dashboard KPIs and drill-downs are text and table based, not colour-only or canvas-only. |

## Automated verification

The release-candidate browser smoke test (`apps/web/scripts/release-candidate-smoke.mjs`) runs
axe-core through `@axe-core/playwright` with the WCAG 2.0, 2.1 and 2.2 A/AA tag set on:

- `/reports` at a 1440 × 1000 desktop viewport.
- `/reports` at a 390 × 844 mobile viewport.
- `/my-work` at a 1440 × 1000 desktop viewport.
- `/controls`, `/assets`, `/vendors`, `/integrations`, `/privacy`, `/automations`, `/governance`,
  `/remediation`, `/search`, `/notifications`, `/ai` and `/profile` at a 1440 × 1000 desktop
  viewport.
- `/governance`, `/remediation` and `/search` at a 390 × 844 mobile viewport, together with
  horizontal overflow checks on those routes.

Latest local run: see the release-candidate smoke result in the delivery report. The run also
checks keyboard behaviour for the skip link, mobile drawer open/close, Escape handling and focus
return, plus horizontal overflow on all core and Phase 8 routes.

Existing Vitest component tests also cover the application shell skip link and mobile drawer
behaviour. The check runs in CI as `npm run smoke:release`.

## Manual review checklist before any production use

- Navigate every page with keyboard only and confirm a logical focus order.
- Test with a screen reader (for example NVDA or VoiceOver) on core journeys.
- Check contrast for text, badges, disabled controls, focus rings and both themes using a
  colour-contrast tool.
- Test browser zoom to 200% and reflow at 320 CSS pixels.
- Confirm error, success and loading messages are announced at the right time.
- Review any future PDF exports, charts or dashboards for accessible alternatives.

## Reporting issues

Record accessibility defects with the page, browser, assistive technology, steps and expected
result. Treat them in the same severity triage process as other product defects.
