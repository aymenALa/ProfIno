---
trigger: glob
globs: "**/*.tsx, **/*.jsx, **/*.css, **/tailwind.config.*"
description: "Lean UI design gate: reuse tokens/components, typography/spacing hierarchy, contrast, responsiveness, keyboard/RTL safety, and adaptive preview approval."
---

# UI Design Gate

## 1. Reuse Before Inventing

- Reuse existing design tokens, CSS variables, and **Tailwind / shadcn/ui** components before creating custom styles or new primitives.
- Keep one consistent visual language per app—no ad-hoc inline colors, mismatched radii, or competing icon/component libraries.
- Extract repeated UI patterns into small composable components instead of duplicating class strings across views.

## 2. Visual Hierarchy & Layout

- Establish clear **typography hierarchy**: distinct page title, section heading, body, and muted metadata scale with readable line heights and line lengths.
- Use consistent **spacing rhythm** (4px/8px Tailwind scale) to group related controls and avoid cramped or overly sparse panels.
- Design **desktop and mobile responsive** layouts from the start; prevent horizontal overflow, clipped tables, or overlapping sticky bars.
- Provide clear **empty, loading, error, and cold-start** states—never leave blank screens or infinite spinners.

## 3. Themes, Accessibility & RTL

- Verify legible **contrast in both light and dark modes** (body text, muted labels, borders, buttons, badges, and focus indicators).
- Maintain full **keyboard accessibility**: visible focus rings, logical tab order, semantic elements, ARIA labels on icon-only buttons, and Escape-to-close overlays.
- Preserve **multilingual / RTL safety (EN / FR / AR)**: use logical properties (`ms-*`, `me-*`, `ps-*`, `pe-*`, `start-*`, `end-*`, `text-start`) so layouts mirror cleanly under `dir="rtl"`.

## 4. Adaptive Preview Gate

- **Small / reuse-first edits** (copy tweaks, bugfixes, adding a field or existing component variant): proceed directly to implementation, build, and visual/QA checks.
- **Novel or complex views** (new dashboards, multi-panel workspaces, onboarding flows, or 3D/WebGL canvases): present a concise **layout plan or preview approval** (sections, responsive behavior, empty/loading states, reused components) before full implementation.
- Pair heavy client canvases (`ssr: false`) with an explicit loading skeleton and graceful fallback view.

## 5. Verification

- Confirm no unintended layout regressions across mobile and desktop widths and both light/dark themes when UI layout changes.
- Run the project's typecheck, lint, and build checks (prefer `.ai/verify-gate.ps1` / `.sh`) before reporting completion.
