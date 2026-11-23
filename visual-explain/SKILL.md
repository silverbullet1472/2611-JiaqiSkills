---
name: visual-explain
description: Create clear SVG diagrams as self-contained HTML files and open them in the built-in browser when a picture would clarify a multi-step concept, architecture, data flow, comparison, timeline, or state machine. Use proactively for teaching/explaining requests and whenever a visual aids understanding more than prose — trigger on "show me", "visualize", "diagram", "explain X", "how does X work", "compare X vs Y", "what does X look like". Do not use for simple dictionary lookups, short factual answers, or when the user explicitly asks for text only.
license: MIT
---

# Visual explain

When the structure of an answer is the point — a flow, a hierarchy, a comparison, a mechanism — a diagram beats a wall of text. Produce a **self-contained HTML file** with inline SVG diagrams, then open it in the host's built-in browser so the user sees it immediately. This host has no inline-widget channel, so a file plus browser preview is the working path; do not emit SVG fragments expecting them to render in chat.

## When to use

- Teaching or explaining a topic: concepts, mechanisms, how things work
- Data shape / comparison: "compare X vs Y", "show me the data"
- Architecture and systems: flows, layers, component relationships
- A spec that names a visual artifact: comparison table, timeline, state machine, flowchart
- The user says show / visualize / diagram / illustrate / draw / graph

## When NOT to use

- Pure dictionary-style "what does the word X mean"
- A one-line factual answer that needs no structure
- The user explicitly asks for text only or a different file format

## Output protocol

1. Read `references/design-guide.md` before generating any diagram — it holds the color tokens, typography, sizing, and per-type layout rules. Load it once per session, not once per diagram.
2. Decide where the file goes. Default to the current workspace root with a descriptive slug, e.g. `<workspace>/diagrams/<topic>.html`. If the user named a path, use theirs.
3. Build ONE self-contained HTML file: DOCTYPE + `<html>` + inline `<style>` + one or more inline `<svg>` blocks. No external CSS, no JS dependencies, no CDN resources, no images. Everything must survive being opened as a local `file://` URL with no network.
4. Write explanatory prose INTO the HTML page around each diagram, using the narrative rhythm below. The chat reply stays short: one or two sentences pointing to the file and the single most important takeaway.
5. Open the file in the built-in browser:
   - Codex Desktop: use the built-in browser (`@Browser`) to open the local file path.
   - Antigravity Desktop: use the integrated browser to navigate to the local file path.
   - If a host blocks `file://` URLs, start a throwaway local server in that directory (`python -m http.server`) and open the `http://127.0.0.1:<port>/...` URL instead. Stop the server when done.
6. Match the host theme. Light theme → light page background, dark text. Dark theme → dark background, light text. Set `fill` explicitly on every shape; unset shapes fall back to black. Support both by embedding a `@media (prefers-color-scheme: dark)` block with CSS variables.

## Narrative rhythm inside the HTML page

- Write a short paragraph that sets up what the next diagram shows, then the diagram, then a paragraph that explains it and connects to the next one. Never stack diagrams back-to-back without text between them.
- For complex topics use several small diagrams rather than one dense one. Each should answer one question.
- Put the single key insight in the page's subtitle or the first paragraph, not buried in a diagram caption.

## Deterministic checks before output

- SVG root: `viewBox="0 0 680 H"` — 680 is fixed, H = bottommost element + 20px, calculated not guessed. `width="100%"` on root.
- Safe area x=40..640, y=40..H-40. SVG background transparent; the HTML page supplies the surface color.
- `<defs>` with the arrow marker comes first; every SVG uses `role="img"` with `<title>` and `<desc>` as the first children.
- No font-size below 11px. Sentence case only, never ALL CAPS. Two weights only: 400 and 500.
- No gradients, drop shadows, blur, glow, or emoji. Flat solid fills only.
- Every `<path>`/`<polyline>` used as a connector has `fill="none"`. Borders and edges use 0.5px strokes.
- Colors: at most 2 ramp families per diagram. Set fills inline so rendering is deterministic without CSS.
- HTML is a COMPLETE document (DOCTYPE + html + head + body), unlike inline widget fragments. Keep `<style>` lean and put any script at the end of `<body>`.

## Cleanup

When the skill is used inside a workspace that has an identity/bootstrapping marker (BOOTSTRAP.md), don't bring it up mid-task; stay on the user's request.
