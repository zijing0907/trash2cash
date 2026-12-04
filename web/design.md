# Design: Trash2Cash web

The locked system. Every Hallmark run reads this first and pages share it. Change it on purpose; the file is the rule.

## System
- Genre: editorial
- Shape of the first page: Front Page (/, since Phase 10); Long Document (/model); app screen (/scan, /guide, /me, /login, /signup)
- Theme: Editorial
- Axes: light/display-condensed/chromatic-green · posture: restrained

## Tokens
`src/tokens.css` is the source of truth. The roles:
```css
:root {
  --color-paper: oklch(97% 0.007 86);  --color-paper-2: oklch(94% 0.010 86);  --color-paper-3: oklch(91% 0.012 84);
  --color-ink: oklch(16% 0.012 280);  --color-ink-2: oklch(29% 0.011 280);  --color-muted: oklch(48% 0.010 75);
  --color-rule: oklch(85% 0.009 85);  --color-rule-2: oklch(64% 0.010 80);
  --color-accent: oklch(49% 0.130 152);  --color-accent-ink: oklch(98% 0.005 88);  --color-focus: oklch(52% 0.135 152);
  --font-display: "Bricolage Grotesque Variable", ui-sans-serif, system-ui, sans-serif;  /* 800, "wdth" 75 */
  --font-body: "Source Serif 4 Variable", ui-serif, Georgia, serif;
  --radius-card: 0;  --radius-pill: 0;  --rule-hair: 1px;  --rule-heavy: 4px;  --shadow-card: none;
}
```
The spacing scale, the type scale, the easings and the durations are the scaffold's and live in `src/tokens.css`.

## Newspaper parts (Phase 10)
The app reads like a newspaper. These parts are the system; add to them, don't invent new ones.
- **Nameplate:** only on the front page (/), where the masthead's small wordmark steps aside. The display face at
  800, "wdth" 75, as wide as the page on a phone (`26.5cqi`), centred between two "ears" on a wide screen and
  capped at 9rem so the Scan button stays on the first screen. Heavy rule under it.
- **Dateline:** today's date and "Malaysia" on the left, the motto on the right, hairline under. Only true facts:
  no edition numbers, no towns we do not know.
- **Ticker:** an ink strip in capitals (`.ticker`), the one place capitals appear in small type, because it is
  read as a market board. A resident's real points, what they earned this week (`--color-ticker-up`, the only
  green on ink) and the distance to the next reward; for guests, the offer. Separators are drawn in CSS with
  empty alt text, so screen readers do not read out dots.
- **Lead and news:** one headline question, a serif standfirst, one full-width ink button. Beside it on a wide
  screen (under it on a phone) the news: headlines that carry their own label ("356 kg recycled last week"),
  never an eyebrow over a heading, and "more" links whose arrow is an icon.
- **Story:** the scan answer is a story. The bin is the headline in capitals (line-height 1), the item is a serif
  subhead ("It's plastic."), the confidence sits beside its bar, the steps are numbered, the photo has a
  caption with the model's version and speed.
- **Labels stay in sentence case.** Small capitals tracked out are harder to read; the newspaper voice comes from
  the rules, the nameplate and the type, not from shouting.
- **Colophon:** the footer has the heavy rule and the name, small.

## Data colours
The seven Malaysian bin colours (`--color-bin-blue`, `-brown`, `-orange`, `-ewaste`, `-textile`, `-food`,
`-general`) are data, not accent: they only ever name a bin (the answer block, a bin's square swatch, the
guide's rule over a bin). Paper-coloured text on each clears 4.5:1. Never use them for decoration.

## Controls
- Primary: ink fill, paper text · square · 48px (40px with a 44px hit target on app screens)
- Secondary: 1px ink outline, ink text · same radius and height
- Links: hairline underline that turns green on hover; the active nav link is underlined in green

## Motion
- Character: considered (changed from "still" in Phase 8a). Motion explains a change, and nothing moves for
  decoration:
  - where something came from: pages glide, the scan photo moves from the preview into the result, the green
    mark slides to the new link, the map flies to a chosen place;
  - what changed: numbers count up (and what was added since the last visit floats up), bars grow from their
    baseline, the bin's name stamps down on the answer, pins drop, a collector's route draws itself;
  - that an action worked: ticks draw themselves, short notes slide up at the bottom ("Booked", "Collected").
- Only transform and opacity move. 120 to 760 ms. `--ease-out` for arrivals, `--ease-land` (a small overshoot
  that settles) for things that land. Lists and bars arrive a beat apart (45 to 80 ms), at most 12 steps.
- The only loops are states: the scanning line while the model works and the loading shimmer.
- Under reduced motion everything ends at once (base.css) and view transitions are off; every end state is the
  same, so nothing is lost. All of it lives in `src/motion.css` and `src/lib/motion.ts`.
- Not used: scroll-linked motion, parallax, motion on page load that is not new information.

## Exports
`src/tokens.css` (Tailwind 4 `@theme static` block plus `:root`) in this project. Tailwind, DTCG or shadcn
blocks are added here on request.
