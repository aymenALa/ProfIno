---
trigger: glob
globs: "**/*.ts, **/*.tsx, **/*.css, next.config.*, package.json"
description: "Next.js App Router, strict TypeScript, Tailwind/shadcn/ui, client islands, cold-start UX, accessibility, and RTL rules."
---

# Next.js & React Rules

## 1. App Router & Strict TypeScript

- Use Next.js **App Router** conventions (`app/` routes, `loading.tsx`, `error.tsx`, `not-found.tsx`).
- Enable strict TypeScript (`strict: true`). Avoid `any`; use `unknown` and narrow with runtime validators (e.g., Zod or lightweight type guards).
- Validate all external API responses and SSE/streaming payloads before rendering or storing state.
- Keep route handlers thin; move reusable API clients, formatters, and schemas into `lib/`.

## 2. Server vs. Client Components

- Default to **Server Components** for data fetching, layout chrome, and static markup.
- Add `"use client"` only on the smallest interactive leaf island (forms, modals, graphs, live streams, browser APIs).
- Never pass sensitive server-only objects or unstripped DB rows into client component props.

## 3. UI Stack & Heavy Client Modules

- Build UI with **Tailwind CSS** and **shadcn/ui** primitives; avoid competing component libraries without justification.
- Manage remote client state, caching, retries, and invalidation with **TanStack Query**.
- Dynamically import heavy WebGL/3D/canvas modules (e.g., `react-force-graph-3d`, chart engines) with `next/dynamic(..., { ssr: false })`.
- Pair every dynamic client module with an explicit skeleton/loading fallback and an error boundary or 2D fallback.

## 4. Free-Tier Cold-Start & Streaming UX

- Treat backend containers as ephemeral and potentially sleeping on free tiers.
- Show an explicit **"Waking server…"** state when initial health/API calls exceed a short threshold (e.g., 2–3s).
- Implement bounded retries with backoff and clear timeout messages—never leave infinite spinners.
- For SSE/streaming AI endpoints, handle abort signals, partial chunks, rate-limit (`429`) banners, and graceful reconnects.

## 5. Responsiveness, Themes, Accessibility & i18n/RTL

- Design mobile-first with responsive breakpoints for desktop and mobile viewports; prevent horizontal overflow.
- Support both **dark and light themes** via CSS design tokens/variables rather than hardcoded colors.
- Ensure keyboard accessibility: visible focus rings, logical tab order, semantic elements, ARIA labels on icon-only controls, and Escape-to-close dialogs.
- Prepare layouts for **multilingual & RTL readiness (EN / FR / AR)**:
  - Use logical CSS properties (`ms-*`, `me-*`, `ps-*`, `pe-*`, `start-*`, `end-*`, `text-start`) instead of `ml-*`/`mr-*`/`left-*`/`right-*`.
  - Respect `<html dir="rtl" lang="ar">` without breaking charts, icons, or flex layouts.
  - Externalize user-facing strings rather than scattering hardcoded copy in business logic.

## 6. Frontend Security Hygiene

- **Never expose secrets** (API keys, service role keys, webhook secrets, signing keys) in `NEXT_PUBLIC_*` environment variables.
- Treat `NEXT_PUBLIC_*` strictly as public browser configuration (public API base URL, public anon key, feature flags).
- Do not render unsanitized HTML (`dangerouslySetInnerHTML`) from user or AI/external content; sanitize strictly or render safe Markdown components.
- Never persist raw session tokens or sensitive PII in `localStorage` when HttpOnly cookies or managed auth sessions are available.

## 7. Performance & Verification

- Use `next/image` and `next/font` where applicable; avoid shipping large unused client bundles.
- Before finishing frontend changes, run the repo's real checks (e.g., `typecheck` / `tsc --noEmit`, `lint`, and `build`).
