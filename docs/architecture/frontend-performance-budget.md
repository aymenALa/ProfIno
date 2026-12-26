# Frontend performance budget

This budget keeps the core ProfIno shell responsive while treating the knowledge graph as an optional visual enhancement.

## Initial thresholds

- **Core route First Load JS:** warn at 160 kB and fail at 200 kB.
- **Lazy knowledge-graph chunk group:** warn at 600 kB and fail at 800 kB.
- **Graph quality:** keep the existing DPR cap (`1`–`1.5`), the small deterministic node set, and demand-driven rendering. Do not add a continuous render loop or heavy post-processing for the prototype.

The thresholds are intentionally conservative starting points. They are checked against the production build output, not development mode or source-file size. A future performance task can tighten them after representative desktop and mobile measurements.

## Current measurement

Before the Task 33 optimization, the production build reported `/` at **295 kB** and **398 kB First Load JS**. The graph was imported directly by `app/page.tsx`, so the route's initial client graph included the visualization dependency path. Browser FPS, Lighthouse, and heap measurements were not available in this environment.

The graph now loads through a client-only `next/dynamic` boundary with a visible loading state. The R3F canvas uses `frameloop="demand"`, so an idle graph does not continuously render. Camera controls and state changes remain responsible for requesting frames during interaction.

After the Task 33 change, the production build reported `/` at **22.4 kB** and **125 kB First Load JS**. Static inspection identified two lazy graph marker chunks totaling **255,028 bytes**; the core route is below budget and the graph group is below the initial lazy budget.

## Measurement procedure

From `apps/web`, run `pnpm.cmd build` and record the `/` route's First Load JS line. Inspect `.next/static/chunks` for the graph lazy chunk and compare its byte size with the lazy-chunk threshold above. If a threshold is exceeded, report it as a warning/failure rather than silently accepting the regression.

Future scaling work includes shared geometries/materials, instanced rendering, worker-based layout, and device-aware quality tiers once the graph grows beyond the current bounded prototype.
