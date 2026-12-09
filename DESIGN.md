---
name: DeFi Protocol Risk Engine
description: Precision Swiss-grid DeFi risk analytics dashboard with semantic light/dark tokens and unmistakable Live vs Demo mode signaling.
colors:
  background-light: "hsl(210 40% 98%)"
  foreground-light: "hsl(222.2 84% 4.9%)"
  surface-light: "hsl(0 0% 100%)"
  surface-muted-light: "hsl(210 40% 96.1%)"
  border-light: "hsl(214.3 31.8% 91.4%)"
  muted-foreground-light: "hsl(215.4 16.3% 46.9%)"
  background-dark: "hsl(222.2 84% 4.9%)"
  foreground-dark: "hsl(210 40% 98%)"
  surface-dark: "hsl(222.2 47.4% 11.2%)"
  surface-muted-dark: "hsl(217.2 32.6% 17.5%)"
  border-dark: "hsl(217.2 32.6% 17.5%)"
  muted-foreground-dark: "hsl(215 20.2% 65.1%)"
  primary: "hsl(243.4 75.4% 58.6%)"
  live-emerald: "#10b981"
  demo-amber: "#f59e0b"
  danger-rose: "#e11d48"
typography:
  display:
    fontFamily: "Space Grotesk, Inter, system-ui, sans-serif"
    fontWeight: 700
    letterSpacing: "-0.015em"
  body:
    fontFamily: "Inter, system-ui, -apple-system, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "0.875rem"
    fontWeight: 500
rounded:
  md: "8px"
  lg: "12px"
  xl: "16px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
components:
  stat-tile:
    backgroundColor: "{colors.surface-muted-light}"
    textColor: "{colors.foreground-light}"
    rounded: "{rounded.lg}"
    padding: "12px 16px"
  card-panel:
    backgroundColor: "{colors.surface-light}"
    textColor: "{colors.foreground-light}"
    rounded: "{rounded.lg}"
    padding: "20px"
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.surface-light}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
---

# Design System — DeFi Protocol Risk Engine

## Overview

DeFi Protocol Risk Engine is an **Operate**-mode financial risk console built with Minimalism & Swiss Style clarity. Every view prioritizes scan speed, tabular numeric alignment (`tabular-nums`), plain-English risk framing, and unmistakable **Live** (emerald) vs **Demo** (amber) mode signaling.

## Colors

- **Surfaces & Borders**: Driven by semantic CSS variables (`--background`, `--foreground`, `--surface`, `--surface-muted`, `--border`, `--muted-foreground`, `--primary`) in `web/src/index.css` and mapped in `web/tailwind.config.js`.
- **Semantic Status Colors** (never rely on color alone — always pair with text + icon/dot):
  - **Safe / Live**: Emerald (`emerald-500` / `emerald-50` / `emerald-800`)
  - **Watch / Demo**: Amber (`amber-500` / `amber-50` / `amber-800`)
  - **Danger**: Orange (`orange-500` / `orange-50`)
  - **Critical / Bad Debt**: Rose (`rose-600` / `rose-50`)
- **Mode Accent**: A `4px` top viewport border (`border-t-emerald-500` for Live, `border-t-amber-500` for Demo) anchors mode awareness across all pages.

## Typography

- **Display & Headings (`h1`, `h2`, `h3`)**: `Space Grotesk` with `-0.015em` tracking.
- **Body**: `Inter` at `line-height: 1.5`.
- **Addresses, Block Numbers & Code**: `JetBrains Mono`.
- **Metrics & Tables**: Always apply `tabular-nums` so numbers align vertically and don't jitter on live updates.

## Layout

- **App Shell (`Layout.tsx`)**: Sticky backdrop-blurred top bar with brand, `[ Live | Demo ]` segmented radio switch + status subline, global search, Demo-only presenter actions, Beginner/Advanced toggle, Copilot/Glossary/Command/Language/Theme controls, and horizontally scrollable primary nav.
- **Content Container**: `max-w-7xl mx-auto px-4 py-6`.
- **Grids**: Prefer fluid `grid-cols-[repeat(auto-fit,minmax(190px,1fr))]` for KPI/slider strips and asymmetric Bento splits (`lg:grid-cols-12` with `7:5` column ratio on Overview).

## Elevation & Depth

- Flat tonal layering with `1px` crisp `border-border` borders and subtle `shadow-sm` (`hover:shadow-md` on `HelpCard`).
- Modals and drawers (`GuidedTour`, `Command Palette`, `CopilotDrawer`, `GlossaryDrawer`) use `bg-black/50` scrims and `shadow-2xl`.

## Shapes

- Cards & sections: `rounded-xl` (`12px`) or `rounded-2xl` (`16px`) for hero panels/modals.
- Controls & buttons: `rounded-lg` (`8px`).
- Mode badges & status pills: `rounded-full`.

## Components

- **`HelpCard`**: Standard section container with title, optional `?` help toggle, freshness badge, loading skeleton, error retry banner, and empty state.
- **`StatTile`**: Extracted metric tile (`label`, `value`, `tone`, `align`, `action`) used across Overview KPIs and Cascade Simulator summaries.
- **`PlainEnglishCard`**: Top-of-page plain-language summary banner paired with semantic status icon.
- **`EcosystemHeatmap`**: CSS Grid risk matrix with 5 risk dimensions + composite score button.
- **`CascadeChart`**: `ResizeObserver`-measured Recharts `BarChart` (`h-[260px]`, `isAnimationActive={false}`) with automatic Applied Price Drop fallback when 0 liquidations occur.

## Do's and Don'ts

- **Do**: Include `dataMode` in every TanStack Query key and `X-Data-Mode` in every API/Copilot request.
- **Do**: Keep `44px` minimum tap targets on primary switches and visible `:focus-visible` outlines on all controls.
- **Don't**: Use emojis as UI icons (use `lucide-react` SVGs), use `ResponsiveContainer` without concrete dimensions, or show Demo crash controls in Live mode.
