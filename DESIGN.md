---
name: Forecast Anything
description: Forecast anything, and check it later. Every public surface is an engraved plate of possible futures, set like a printed broadside.
colors:
  paper: "#efe7d6"
  paper-deep: "#e6dcc6"
  ink: "#151310"
  ink-soft: "#4a443b"
  signal-red: "#b8301c"
  signal-red-press: "#9a2615"
  blueprint-blue: "#2140a8"
  blueprint-blue-faint: "rgb(33 64 168 / 0.42)"
  press-white: "#fff8ee"
  hairline-ink: "rgb(21 19 16 / 0.25)"
  command-wash: "rgb(255 252 244 / 0.5)"
typography:
  display:
    fontFamily: "Anton, Oswald, sans-serif"
    fontSize: "clamp(2.5rem, 6.6vw, 6rem)"
    fontWeight: 400
    lineHeight: 0.94
    letterSpacing: "-0.005em"
  headline:
    fontFamily: "Anton, Oswald, sans-serif"
    fontSize: "clamp(2.6rem, 5.4vw, 5rem)"
    fontWeight: 400
    lineHeight: 0.94
    letterSpacing: "-0.005em"
  title:
    fontFamily: "Anton, Oswald, sans-serif"
    fontSize: "1.6rem"
    fontWeight: 400
    letterSpacing: "0.02em"
  lede:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "clamp(1.15rem, 1.5vw, 1.35rem)"
    fontWeight: 400
    lineHeight: 1.45
  body:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "1.125rem"
    fontWeight: 400
    lineHeight: 1.55
  caption:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "0.95rem"
    fontWeight: 400
  label:
    fontFamily: "Anton, Oswald, sans-serif"
    fontSize: "0.95rem"
    fontWeight: 400
    letterSpacing: "0.06em"
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, Menlo, monospace"
    fontSize: "0.9rem"
    fontWeight: 400
  plate-annotation:
    fontFamily: "JetBrains Mono, ui-monospace, Menlo, monospace"
    fontSize: "13px"
    fontWeight: 400
    letterSpacing: "0.12em"
rounded:
  none: "0px"
spacing:
  gutter: "clamp(20px, 4vw, 56px)"
  measure: "34rem"
  section-top: "clamp(72px, 12vh, 140px)"
  block: "clamp(36px, 5vh, 56px)"
  rule-gap: "clamp(28px, 4vh, 44px)"
  column-gap: "clamp(28px, 4vw, 64px)"
  sheet-max: "1440px"
components:
  button-primary:
    backgroundColor: "{colors.signal-red}"
    textColor: "{colors.press-white}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "17px 26px"
  button-primary-hover:
    backgroundColor: "{colors.signal-red-press}"
    textColor: "{colors.press-white}"
  quiet-link:
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    padding: "0 0 5px"
  command:
    backgroundColor: "{colors.command-wash}"
    textColor: "{colors.ink}"
    typography: "{typography.mono}"
    rounded: "{rounded.none}"
    padding: "16px 18px"
  copy-button:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "0 20px"
  copy-button-hover:
    backgroundColor: "{colors.signal-red}"
  copy-button-done:
    backgroundColor: "{colors.blueprint-blue}"
  masthead-nav-link:
    textColor: "{colors.ink}"
    typography: "{typography.label}"
  field:
    backgroundColor: "{colors.press-white}"
    textColor: "{colors.ink}"
    typography: "{typography.mono}"
    rounded: "{rounded.none}"
    padding: "0 12px"
  field-label:
    textColor: "{colors.ink}"
    typography: "{typography.label}"
---

# Design System: Forecast Anything

## Overview

**Creative North Star: "The Engraved Plate"**

This is the design system for every public surface of Forecast Anything: the site, the receipt, the Hugging Face Space and any new page, form or image made for people outside the codebase. Read it before any visual work; [Surfaces](#surfaces) says how it applies to each one. The console is the one exception.

Each surface is a scientific plate of possible futures, set like a printed broadside. Unbleached paper carries carbon-black ink, condensed capitals carry the headlines, and every claim sits beside a figure, a table or a caption that can be checked. The page reads top to bottom as one sheet: a masthead rule, a plate that bleeds off the right edge, then sections that each open with an ink rule drawn across.

Density is editorial rather than dashboard. Large type and generous vertical breaks alternate with fine engraved detail (construction rings, register marks, ruler ticks, hatching). Ornament is always instrument: rings and spokes are construction lines, the ruler is a working scale, hatching encodes "known" or "measured".

The world rejects the dark AI-tool landing page: no terminal hero, no feature cards, no rounded boxes, no glows.

**Key Characteristics:**
- Paper ground with a faint fractal-noise fibre texture, never flat white.
- Three inks with fixed jobs: black for content, signal red for the cutoff and the one primary action, blueprint blue for construction and annotation.
- Anton uppercase for headlines and labels, Libre Caslon Text for reading, JetBrains Mono for commands, figures and plate annotations.
- Hairline ink rules (1px and 1.5px) separate everything; there are no cards, no shadows and no radii.
- Figures and tables carry numbered captions ("Fig. n.", "Table n.").
- Motion engraves: lines draw in once, rules draw across, bars grow. Nothing loops.

## Colors

A three-ink print palette on warm unbleached paper.

### Primary
- **Signal Red** (signal-red): the cutoff rule, cutoff dot and ring, the forecast median, the ruler's cut index, the "issued" line in figures, the filled portion of result bars, step numerals, link hover and text selection. It is also the primary button.
- **Pressed Red** (signal-red-press): the primary button's hover state only.

### Secondary
- **Blueprint Blue** (blueprint-blue): construction and annotation. Strong rings, register marks, the grid patch, plate annotations in mono caps, publish ticks and times in figures, later-arriving observation dots, the keyboard focus outline, and the copy button's "Copied" state.
- **Faint Blueprint** (blueprint-blue-faint): the fine construction rings and spokes behind the plate. Decorative only; never carries text.

### Neutral
- **Plate Paper** (paper): page ground under the fibre texture, `theme-color`, favicon ground, text on ink.
- **Deep Paper** (paper-deep): the fill of "known" cells in figures, under hatching.
- **Carbon Ink** (ink): text, headings, the observed series, possible-future strokes, all structural rules, ruler ticks, the copy button and hatching.
- **Soft Ink** (ink-soft): captions, footnote text, row sub-labels, the colophon, the italic aside.
- **Press White** (press-white): text on the red button.
- **Hairline Ink** (hairline-ink): body-row dividers in the results table.
- **Command Wash** (command-wash): the translucent paper fill inside a command block.

### Named Rules
**The Three Inks Rule.** Black is content, red is the cutoff and the one action, blue is construction and annotation. A colour never changes job: blue never fills a button at rest, red never draws a construction line.

**The One Red Action Rule.** Signal red fills exactly one kind of control, the primary call to action. Every other control is ink, an underline, or ink-on-paper.

## Typography

**Display Font:** Anton (with Oswald, sans-serif)
**Body Font:** Libre Caslon Text, 400, 400 italic and 700 (with Iowan Old Style, Georgia, serif)
**Label/Mono Font:** JetBrains Mono, 400 to 500 (with ui-monospace, Menlo, monospace)

All three are self-hosted WOFF2 subsets under the SIL Open Font License, latin and latin-ext ranges, `font-display: swap`; the Anton latin file is preloaded.

**Character:** A poster condensed sans set in capitals against an eighteenth-century book serif: the broadside headline over the printed explanation. Mono appears only where a machine value is shown.

### Hierarchy
- **Display** (Anton 400, clamp(2.5rem, 6.6vw, 6rem), line-height 0.94, uppercase): the hero headline only, one phrase per line, lines kept unbroken.
- **Headline** (Anton 400, clamp(2.6rem, 5.4vw, 5rem), line-height 0.94, uppercase, max 18ch, balanced wrap): section titles. The closing headline grows to clamp(3rem, 8vw, 6rem) at 14ch.
- **Title** (Anton 400, 1.6rem, 0.02em, uppercase): step titles and results-table row names.
- **Brand** (Anton 400, clamp(1.75rem, 3vw, 2.6rem), uppercase, line-height 1): the masthead name.
- **Lede** (Caslon 400, clamp(1.15rem, 1.5vw, 1.35rem), line-height 1.45, max 34rem): the paragraph under a section headline. The hero lede is clamp(1.15rem, 1.6vw, 1.45rem) at line-height 1.4, max 28rem.
- **Body** (Caslon 400, 1.125rem, line-height 1.55): reading text. Supporting notes drop to 1rem; the colophon to 0.9rem.
- **Caption** (Caslon 400 italic, 0.95rem, Soft Ink): figure and table captions, max 46rem, opened by an upright Anton "Fig. n." or "Table n." in Carbon Ink.
- **Label** (Anton 400, 0.95rem, 0.06em, uppercase): nav links, buttons, quiet links, table column heads, the copy button.
- **Mono** (JetBrains Mono, 0.86em inline; 0.9rem in command blocks; 1.25rem for table figures): commands, inline code, numeric results. Tables use tabular lining numerals.
- **Plate annotation** (JetBrains Mono, 12 to 13px in SVG units, 0.08 to 0.12em, uppercase, Blueprint Blue or Signal Red): labels inside figures.

### Named Rules
**The Capitals Are Display Rule.** Uppercase belongs to Anton alone. Caslon is never set in capitals, and Anton is never set in sentence case.

**The Mono Means Machine Rule.** JetBrains Mono appears only for commands, code, measured figures and plate annotations. Reading prose is never mono.

## Layout

The page is one sheet with a fluid side gutter (clamp(20px, 4vw, 56px)). Sections are capped at 1440px and centred; text runs inside a 34rem measure, notes and captions inside 46rem.

- **Masthead:** brand left, nav right, sitting on a 1.5px ink rule inset by the gutter.
- **Hero (above 980px):** the copy column (max 44rem) sits in front of the plate, which is absolutely positioned from 27% of the width to the right edge, starting 96px above the hero and masked to transparent at its top 9% and bottom 12%. The hero fills min(100svh minus 82px, 920px).
- **Sections:** top padding clamp(72px, 12vh, 140px), then a 1.5px ink rule, then the headline, lede and content. Block gaps run clamp(36px, 5vh, 56px).
- **Steps:** three equal columns, gap clamp(28px, 4vw, 64px), each topped by a 1px ink rule.
- **Install:** two columns at 1.4fr and 1fr.
- **Closing:** left-aligned, with large top padding (clamp(96px, 16vh, 180px)).

**At 980px and below:** the plate returns to flow and bleeds to both screen edges at a 1000/940 aspect ratio; plate annotations scale up to stay legible and the coordinates hide; steps, install and colophon stack to one column; Fig. 2 scrolls horizontally inside its own frame (min 620px). **At 640px and below:** the masthead keeps only its last link (GitHub); the results table drops its header and becomes two-column cards per row, each value labelled by an Anton caption above it.

## Elevation & Depth

The system is flat. There are no box shadows anywhere. Depth comes from print: the paper's fibre texture, the plate's mask fade into the paper, layering of the hero copy over the plate (z-index only), and line weight (2.6 to 3px for the series and median, 0.4 to 0.9px for construction).

### Named Rules
**The Ink-Not-Light Rule.** Hierarchy is made with line weight, ink colour and hatching, never with shadow, blur or glow.

## Shapes

Every corner is square (0px). Forms are lines, not boxes: 1.5px ink rules for structural edges (masthead, section rules, table head, colophon, command block border) and 1px rules for secondary dividers (steps, the "then ask" block, quiet-link underline). Hatching is a 45-degree ink line at 5 to 6 unit spacing, used for "known" regions in figures and as the empty track of result bars. Circles appear only inside figures: construction rings, register marks, the cutoff dot and ring, observation dots. Arrows are hand-drawn inline SVG strokes (square caps, 1.6 stroke) in three directions: out, right, down.

## Components

### Buttons
Printed, square and loud, used once per viewport at most.
- **Shape:** square (0px).
- **Primary:** Signal Red fill, Press White Anton label at 1.15rem, 0.06em tracking, padding 17px 26px, followed by a right arrow.
- **Hover / Focus:** fills to Pressed Red over 0.2s on the house ease; pressing nudges it down 1px. Focus is the global 2px Blueprint Blue outline offset 3px.
- **Quiet link:** an Anton uppercase label with a 1px ink underline 5px below; turns red on hover like every link.

### Form fields
A form is a line of labelled frames, never a card.
- **Label:** Anton uppercase at 0.95rem, 0.06em tracking, Carbon Ink, above the field.
- **Frame:** 1px ink border, Press White fill, square, 52px tall. One border per field: a framework's inner input loses its own border, background and shadow.
- **Value:** JetBrains Mono at 1rem in Carbon Ink, because the value is a machine name (a package, a title); placeholders in Soft Ink.
- **Row:** fields and the primary button share one row on a 1px ink rule, bottoms aligned, 16px apart; below 640px they stack at full width.
- **Focus:** the global 2px Blueprint Blue outline offset 2px.
- **Errors:** a paper slip in the result's place with an upright Anton "No receipt." and the reason in Caslon, never a red toast.

### Command block
A typeset command, not a terminal.
- **Frame:** 1.5px ink border, translucent paper wash, square.
- **Command:** JetBrains Mono 0.9rem, padding 16px 18px, a "$ " prompt hidden from assistive tech, horizontal scroll inside the block rather than wrapping.
- **Copy button:** a solid ink slab at the right with a paper Anton label "Copy". Hover turns it red; success turns it blue and reads "Copied" for 1.8s; failure reads "Select it". It is hidden until the clipboard API is present, so the block stands alone without JavaScript.

### Navigation
- **Masthead:** Anton uppercase links at 0.95rem with 0.06em tracking, no underline, red on hover; the GitHub link carries an outbound arrow. Below 640px only GitHub remains.
- **Colophon:** a 1.5px top rule, Soft Ink 0.9rem legal text on the left, plain underlined links on the right; stacks below 980px.
- **Inline links:** inherit colour, 1px underline offset 0.2em, red on hover.

### Engraved plate (signature)
The hero figure is an interactive SVG plate. Behind: faint blue construction rings every 50 units with every third ring stronger, 36 radial spokes, four register crosshairs, a small grid patch and mono coordinates. In front: the observed series as a 2.6px ink line, a fan of possible futures as 0.65px ink strokes at half opacity, later-arriving values as small blue dots, and the median as a 3px red line. A red vertical cutoff rule with a dot and ring marks "known until here"; a red triangular index rides an ink ruler at the bottom. Dragging anywhere on the plate (or using the hidden range input with the keyboard) moves the cutoff along the ruler and redraws history, fan, median and dots from that moment. Focusing the input outlines the index in blue. The static render is complete without JavaScript.

### Ruler
An ink baseline with a tick per step, long ticks every fifth, a red triangular cut index above, and a mono blue instruction below.

### Figures and captions
Figures are inline SVGs in the same three inks: ink axes and outlines, hatched Deep Paper for what is known, blue for publication times, red for the moment a forecast is issued, Anton for figure labels. Every figure and table has a caption below it in italic Caslon, opened by an upright Anton numeral label.

### Results table
Full width, collapsed borders, tabular lining numerals. Header cells are Anton labels on a 1.5px ink rule; rows are divided by Hairline Ink. Row names are Anton titles with a Caslon sub-line in Soft Ink. Figures are JetBrains Mono at 1.25rem. A result bar precedes the headline figure: a 12px track hatched in ink at 135 degrees, filled in Signal Red from the left in proportion to the value. Below 640px each row becomes a labelled two-column card.

### Steps list
A numbered ordered list in three columns. Each item has a 1px ink top rule, a large Signal Red Anton numeral (clamp(3.5rem, 6vw, 5.5rem)) drawn from a CSS counter, an Anton title and a Caslon paragraph.

### Motion
One easing for the whole world: cubic-bezier(0.16, 1, 0.3, 1). Motion is progressive enhancement; the page is complete without it.
- **Engrave in (on load, once):** the observed line strokes in over 1.4s; the futures stroke in over 1.5s from 0.9s, fading to 0.42 opacity with a 6ms stagger; the median strokes in over 1.2s from 1.8s; later dots fade to 0.75 opacity with a 15ms stagger from 2.6s.
- **Rule drawing across (on scroll, once per section):** at 20% in view, the section rule scales from 0 to full width from the left over 0.9s, then the headline wipes up from a clip with a 0.2em rise over 0.8s after 0.15s.
- **Bars growing:** each result bar's red fill scales from the left over 1s once fully in view.
- **State transitions:** button and copy-button colour changes at 0.2s.
- **Reduced motion:** no engraving, no rule draw, no headline wipe, no bar growth, and smooth scrolling is turned off. Every element renders in its final state. Dragging the cutoff still works because it is direct manipulation, not animation.

## Do's and Don'ts

### Do:
- **Do** keep the paper texture on the body and set every surface on it; the only filled surfaces are the red button, the ink copy slab and the translucent command wash.
- **Do** separate content with 1.5px ink rules for structure and 1px rules for subdivision.
- **Do** open every section with a rule drawn across the sheet, then an Anton uppercase headline.
- **Do** caption every figure and table below it with an upright Anton "Fig. n." or "Table n." followed by italic Caslon.
- **Do** use JetBrains Mono for every command, code fragment and measured figure, with tabular lining numerals in tables.
- **Do** keep motion to drawing strokes and rules once, on the single ease cubic-bezier(0.16, 1, 0.3, 1), and render final states under reduced motion.
- **Do** make every interactive figure complete as a static SVG first, with a keyboard-operable control behind any drag.

### Don't:
- **Don't** add rounded corners, cards, panels with shadows, glows, or colour gradients (the plate's edge mask and the hatched bar track are the only gradients, and both are print devices).
- **Don't** use a dark terminal-style hero or feature-card grid.
- **Don't** fill a second control in Signal Red, or use red or blue for anything outside their ink jobs.
- **Don't** set Libre Caslon Text in capitals or Anton in sentence case.
- **Don't** put small uppercase kicker labels above headlines; a section opens with its rule and headline only.
- **Don't** use icon fonts or glyph icons; arrows and marks are inline SVG strokes.
- **Don't** loop, bounce or parallax anything.

## Surfaces

The tokens, type and rules above apply to every surface below. Where a surface cannot carry part of the system, it drops that part and keeps the rest; it never substitutes a framework default.

- **Site** (`site/`): the full system, with self-hosted fonts, the paper texture, the engraved plate and motion.
- **Receipt** (`apps/console/src/mcp-app/`: the MCP view, its PNG export, the demo HTML file and the terminal receipt): runs in a sandbox with no network, so families fall back to system stacks (Impact for Anton, Iowan Old Style for Caslon, ui-monospace for JetBrains Mono). No texture and no motion. It ends with "Made with Forecast Anything" and the repository link.
- **Hugging Face Space** (`packaging/huggingface-space/`): a Gradio page set as one sheet: masthead on a 1.5px rule, the headline "See what comes next. Check it later.", a Caslon lede, the form row, the receipt in a 1px ink frame, then a colophon with the install command. Fonts come from Google Fonts because the host cannot serve the site's files. No texture.
- **Images for sharing** (`site/public/og-image.png`, repository social preview, launch images): paper ground, Anton headline, the plate's three inks.
- **Any new page:** start from the site's tokens and the components above.

### Third-party frameworks
When a framework draws the page (Gradio, a docs theme, a hosted form):
- Set the page to paper in both colour schemes. A framework's dark mode is a dark terminal look, which this system rejects.
- Remove the framework's radii, shadows, panel fills and accent colours rather than restyling them; set the palette through its theme where it has one, and through CSS where it does not.
- Keep the framework's own footer only if it is quiet: Soft Ink, mono, small.
- Check desktop and a 375px phone: no horizontal overflow, and the headline keeps its lines.

## Console (separate surface)

The optional console in `apps/console` is a different surface with its own established stylesheet, `apps/console/src/styles.css`. None of the tokens, type, components or motion above apply to it. Do not carry the engraved-plate world into the console unless a redesign of the console is explicitly requested.
