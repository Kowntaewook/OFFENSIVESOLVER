---
name: OFFENSIVESOLVER
description: A local red-accented CTF control room for parallel challenge solving.
colors:
  action-red: "#c83037"
  signal-red: "#df343b"
  coal-black: "#111113"
  sidebar-charcoal: "#171619"
  panel-charcoal: "#19191c"
  raised-charcoal: "#242326"
  main-text: "#f4f1f2"
  muted-text: "#979297"
  divider: "#302e32"
  confirmed-green: "#78bb8a"
  queued-amber: "#d5a340"
  challenge-violet: "#c0a2d1"
  challenge-blue: "#a9b1e2"
typography:
  display:
    fontFamily: "Geist Sans, Arial, Helvetica, sans-serif"
    fontSize: "29px"
    fontWeight: 600
    letterSpacing: "-0.04em"
  title:
    fontFamily: "Geist Sans, Arial, Helvetica, sans-serif"
    fontSize: "13px"
    fontWeight: 600
  body:
    fontFamily: "Geist Sans, Arial, Helvetica, sans-serif"
    fontSize: "12px"
    fontWeight: 400
  label:
    fontFamily: "Geist Sans, Arial, Helvetica, sans-serif"
    fontSize: "10px"
    fontWeight: 700
    letterSpacing: "0.14em"
  label-mono:
    fontFamily: "Geist Mono, SFMono-Regular, Consolas, monospace"
    fontSize: "9px"
    fontWeight: 400
rounded:
  base: "0.65rem"
  sm: "6px"
  md: "8px"
  lg: "12px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
components:
  button-primary:
    backgroundColor: "{colors.action-red}"
    textColor: "#ffffff"
    rounded: "{rounded.sm}"
    padding: "0 10px"
    height: "32px"
  button-primary-hover:
    backgroundColor: "#e23b43"
  button-secondary:
    backgroundColor: "#1a191c"
    textColor: "#c7c2c7"
    rounded: "{rounded.md}"
    padding: "0 10px"
    height: "32px"
  field:
    backgroundColor: "#141316"
    textColor: "#ebe6ea"
    rounded: "{rounded.sm}"
    padding: "0 10px"
    height: "34px"
  panel:
    backgroundColor: "{colors.panel-charcoal}"
    textColor: "{colors.main-text}"
    rounded: "{rounded.lg}"
    padding: "16px"
  status-pill:
    backgroundColor: "#331f22"
    textColor: "#f08c90"
    rounded: "{rounded.base}"
    padding: "0 6px"
    height: "20px"
  challenge-row:
    backgroundColor: "{colors.panel-charcoal}"
    textColor: "{colors.main-text}"
    padding: "12px 16px"
  navigation-item:
    backgroundColor: "#332123"
    textColor: "#ffb2b4"
    rounded: "{rounded.sm}"
    padding: "8px 10px"
    height: "36px"
  worker-card:
    backgroundColor: "#1b1a1d"
    textColor: "{colors.main-text}"
    rounded: "{rounded.md}"
    padding: "12px"
  trace-row:
    backgroundColor: "#1b1a1d"
    textColor: "#d18a8e"
    rounded: "{rounded.sm}"
    padding: "8px 10px"
---

# Design System: OFFENSIVESOLVER

## Overview

**Creative North Star: "The Redline Control Room"**

OFFENSIVESOLVER carries the compact ARTEX administration shell into a local CTF control room. Charcoal surfaces keep the challenge queue, worker lanes, trace output, and CTFd responses in one readable workspace. Red marks actions and active work; green marks healthy readiness and accepted results.

The page leads with watcher status, then keeps queue and parallel workers side by side, with throughput and activity below. Dense data stays in rows and panels, and empty states explain the next setup step. The supplied devil mark identifies the product; other interface status uses icons and color. Motion stays short and functional around controls and the mobile drawer.

**Key Characteristics:**
- ARTEX-style side rail with Workspace and System groups, compact top bar, dense data panels, and a mobile navigation drawer.
- Red for actions and live work; green for ready states and CTFd-accepted solves; amber for queued work.
- Challenge identity, solver traces, and event results remain visible without fabricated competition data.

## Colors

The dark neutral shell carries a restrained red action palette, with distinct state colors and small category accents.

### Primary
- **Action Red** (#c83037): Main watcher action; related red shades carry secondary calls to action.
- **Signal Red** (#df343b): Theme primary and focus-ring color; brighter red shades mark active work.

### Neutral
- **Coal Black** (#111113): Application canvas and top bar.
- **Sidebar Charcoal** (#171619): Side rail and inset provider-card footer.
- **Panel Charcoal** (#19191c): Queue, worker, provider, and activity panels.
- **Raised Charcoal** (#242326): Secondary controls and muted surfaces.
- **Main Text** (#f4f1f2): Primary interface text.
- **Muted Text** (#979297): Supporting copy and metadata.
- **Divider** (#302e32): Shared theme border and panel separation.

### Status and Category Accents
- **Confirmed Green** (#78bb8a): Healthy local/provider cues and successful trace markers; the solved pill uses a nearby green shade.
- **Queued Amber** (#d5a340): Queued challenge state.
- **Challenge Violet** (#c0a2d1) and **Challenge Blue** (#a9b1e2): Category marks for reversing and crypto challenges, not general interface accents.

**The Accepted Result Rule.** Green can communicate readiness, but a candidate counts as solved only after the connected CTFd instance accepts it.

## Typography

**Display / Body / Label-Mono Fonts:** Geist Sans for interface copy and headings, with Arial and Helvetica fallbacks; Geist Mono for model names, IDs, timestamps, and traces, with SFMono-Regular and Consolas fallbacks. Sans text stays compact, while mono values keep machine-readable data distinct.

### Hierarchy
- **Display** (600, 24–29px, -0.035 to -0.04em tracking): Page titles; the overview title reaches 29px on desktop.
- **Title** (600, 12–13px): Panel headings and challenge names.
- **Body** (400, 9–12px): Supporting copy, descriptions, and event text; 12px is the common upper size.
- **Label** (700, 8–10px, uppercase, .06–.14em tracking): Status pills, table headings, and compact section labels.
- **Label-Mono** (400, 8–10px): Timestamps, model identifiers, timings, and trace output.

## Layout

The desktop rail is 16rem wide; below 768px it becomes an 18rem off-canvas drawer. The content column is capped at 1600px, with 16px gutters on narrow screens and 28px from the `md` breakpoint. The top bar is 54px tall. The base spacing rhythm is 4px; common panel padding is 12–16px, with 16px between major sections.

At `xl` (1280px), the overview pairs a wider challenge queue with parallel worker lanes, then places throughput beside recent activity. The challenge, agent, and provider views use similarly responsive two-column layouts. The layout uses `sm` (640px), `md` (768px), `lg` (1024px), and `xl` (1280px) breakpoints, then stacks content at narrower widths.

## Elevation & Depth

The workspace is mostly flat: panel fills and one-pixel borders define structure. A soft red glow marks the brand icon, the field focus ring is a low-opacity red outline, and transient notices use a deeper neutral shadow.

**Shadow Vocabulary:**
- `0 5px 22px rgba(165,28,36,.3)` — the red brand icon.
- `0 0 0 2px rgba(223,52,59,.13)` — focused provider fields.
- `0 25px 50px -12px rgba(0,0,0,.25)` — transient notice surface.

## Shapes

Fields use a 6px radius, compact controls use an 8px radius, and major panels use a 12px radius; status pills use the root 0.65rem radius. Thin borders define card and row edges. Clipping is limited to panel contents, scrolling traces, and the off-canvas drawer.

## Components

**Buttons.** The watcher action uses Action Red, white text, and a 6px corner; its hover color brightens. Secondary actions use a charcoal fill, border, and muted text. Focus receives a visible red ring, press feedback shifts the button by 1px, and disabled controls dim.

**Inputs.** Provider fields use a near-black fill, a thin gray border, and 34px height. Focus changes the border to red and adds a faint ring; disabled fields dim. Secret inputs mask saved credentials.

**Status pills.** Compact outlined labels pair text with a state dot: red for solving, amber for queued, green for solved, and gray for open or inactive. Green readiness labels identify the local engine, source, or provider state separately from solve confirmation.

**Panels and cards.** Queue, worker, provider, and activity sections use charcoal fills, one-pixel borders, and 12px corners. A heading row and divider separate panel context from its data; smaller worker cards sit on a raised charcoal surface.

**Navigation.** The 16rem desktop rail groups Overview, Challenges, and Agents under Workspace, with Integrations and Activity log under System. The competition card shows the active source. Below 768px it opens as an 18rem drawer. The active destination receives a red-tinted fill and lighter red text without an edge marker.

**Challenge row.** Each queue row keeps its category, challenge name, points, solve count, and status together. A category mark uses violet for reversing and blue for crypto; action affordances stay quiet until hover.

**Worker lane and trace.** Worker cards group the challenge identity with per-model status. Selecting a lane opens its tool calls, results, and coordinator guidance in a scrollable trace panel; trace values use Geist Mono.

## Do's and Don'ts

### Do:
- **Do** use `#c83037` for the primary watcher action and `#df343b` for focus and theme-primary state.
- **Do** distinguish ready or connected states from CTFd-accepted solves, even when both use green.
- **Do** keep challenge identity, worker state, trace evidence, and submission response visible in compact rows and panels.
- **Do** show live zero states and the next configuration step instead of filling the board with sample competition results.
- **Do** keep the 16rem desktop rail, 18rem mobile drawer, and 6px / 8px / 12px corner rhythm.

### Don't:
- **Don't** call an unsubmitted or unverified candidate solved.
- **Don't** invent live counts, competition events, or solve-speed claims.
- **Don't** use green readiness cues as proof that a flag was accepted.
- **Don't** add a decorative grid or unrelated hero artwork to the operator surface.

