### Color

- Make every fill, stroke, text, border, shadow, chart, and canvas color theme-aware. Never hardcode light or dark palettes such as white panels, off-white backgrounds, black text, slate strokes, or Tailwind color literals.
- Keep text readable against its actual background. Muted or secondary colors must retain clear contrast; never use `.text-muted` inside `.card` or another filled container unless its background preserves that contrast.
- Available theme variables include `--background`, `--foreground`, `--card`, `--card-foreground`, `--popover`, `--popover-foreground`, `--primary`, `--primary-foreground`, `--secondary`, `--secondary-foreground`, `--muted`, `--muted-foreground`, `--accent`, `--accent-foreground`, `--destructive`, `--border`, `--input`, `--ring`, `--blue`, `--orange`, `--green`, `--red`, `--purple`, and `--yellow`.
- Never add decorative borders, outlines, or strokes to progress tracks, meters, bars, stacked segments, or other filled quantitative marks. Use a subtle neutral or translucent track and distinguish marks with fill, contrast, spacing, or opacity.
- For categorical data use `--viz-series-1` through `--viz-series-6` for chart series and diagram paths. In diagrams, start with the first two series colors. Use `color-mix()` to tint panel headers and nodes and give borders and arrows a stronger shade. Keep each path the same color across panels.
- Use [one color range](chart-examples.md#related-plots-and-html-colors) and consistent symbols across marks, legends, labels and controls. On series buttons, keep the marker visible. Override the default `.btn[aria-pressed="true"]` fill with a subtle tint of that series and use its color for the selected border. Keep the text legible.
- Pair color with text, shape or line style. Keep the selection apparent without color.
- Use `.btn-primary` for high-emphasis actions. For controls without a data color, use the built-in selected styles (`aria-pressed="true"`, `aria-selected="true"` or `.is-selected`). Use `--primary` and `--primary-foreground` for custom filled selections. Reserve `--accent` and `--accent-foreground` for soft highlights. Active `.nav-pills` stay neutral.

### Typography

- Prefer the host's type scale (`--font-size-base`) and line heights, with regular (`400`) or medium (`500`) body text. At the default scale, body text is 14px and `.text-small` is 12px.
- Use `h1`, `h2` or `h3` for headings. Avoid titles that repeat the prompt or duplicate nearby text.
- Use `.tabular-nums` on changing or aligned numbers. Avoid it for editorial or decorative numerals.
- Headings and paragraphs have zero margins. Prefer spacing relative to `--font-size-base` and keep titles and subtitles together.

### Interactive explainer or simulation

- For simple explainers use compact controls, one dominant visual and one short selection detail. For analytical comparisons allow linked evidence and inspection within the figure. Default to no summary cards; allow up to three only when changing metrics are central.
- Crop empty space and fit the available inline width. For step-throughs, add only requested step controls and update one current visual; never add parameter controls, formulas, metric cards, or side-by-side steps unless asked.

### Dense categorical grid

- Use one compact horizontal selected-item summary, then a grid with exactly one readable identifier per cell, then one small legend. Render only that identifier as visible cell text; put all other metadata in an accessible label or one summary line, not badges or fact grids. Allow only selection unless asked.

### Part-to-whole or time allocation

- Use compact metrics and one stacked chart of category allocation per period. Never substitute totals-only bars or duplicate it as a heatmap and totals chart.

### Author and edit


```html
<div id="plot" data-visualize-await-ready></div>
<script type="module">
import * as Plot from "https://persistent.oaistatic.com/plugins/visualize/charts/1.13.7/plot.js"

const host = document.getElementById("plot");
const rows = [{day:"Mon",orders:9},{day:"Tue",orders:12},{day:"Wed",orders:17}]
Plot.mount(host,{title:"Daily orders",marks:[Plot.barY(rows,{x:"day",y:"orders",tip:true})]})
</script>
```



### Authoring defaults

Annotate the chart so its main finding is apparent at a glance. Directly label important observations, explain meaningful regions and reference lines, and use visual emphasis to distinguish exceptions from context. Reserve hover for secondary detail.

For nonnegative heatmaps, use numeric `Plot.cell` fills and `color:{domain:[0,max],legend:true}`. Leave the palette unset so cells and legend share the theme's `--viz-series-1` ramp.

`Plot.areaY` defaults to light fills and matching top lines. Stack additive parts by `fill` with `Plot.areaY` or `Plot.barY`. Check bucket totals, restack on toggles and show contributions in tips. Compare rates, averages and overlaps separately.

For categories or evenly spaced periods, draw `Plot.lineY` after `Plot.barY`. For irregular time intervals, use `Plot.rectY` with actual start and end dates and put the line on the same time scale. Align panels for unlike units unless asked to combine.

Use automatic ticks. Set `tip:true` on each mark to inspect, including each line. For interactive legends use `color:{legend:true},toggleSeries:true`.

[Histograms](chart-examples.md#histograms-and-frequency-curves) use `Plot.binX` for samples only. Never re-bin counts. See [more examples](chart-examples.md).

### Chart widgets

Reuse the Plot import. Use only `Plot.mount`.

Use in `marks`.

- [box](components/box.md) `Plot.box({East:[3,5,8],West:[2,4,9]})` includes caps, outliers and a grouped quartile tooltip.
- [funnel](components/funnel.md) `Plot.funnel({Visits:90,Paid:12})` shows counts, share of entrants, step conversion and drop-off on hover.
- [pie](components/pie.md) `Plot.pie({Used:7,Free:3},{innerRadius:0})` fills the center. Omit innerRadius for a donut.
- [sankey](components/sankey.md) `Plot.sankey([{source:"Web",target:"Paid",value:8}],{linkStyle:"ribbon"})` traces flows.
- [waterfall](components/waterfall.md) `Plot.waterfall({Sales:8,Fees:-2},{beginning:10})` ends at 16. Sort independent drivers by signed change ↓ regardless of listing order. Preserve explicit sequences, dates and causal steps.

### Shared controls

Use buttons for a few choices that fit comfortably in one row. Otherwise use a dropdown.

Native inputs need no import.

For [filters](controls.md), use `const view=Plot.mount(host,options)` then `view.update(options)` on change. Keep summaries outside the host with unique IDs.

Import alongside Plot. Group controls in `.visualize-controls`.

```js
import "https://persistent.oaistatic.com/plugins/visualize/charts/1.13.7/controls.js"
```

- [date range](components/date_range.md) `<dash-date-range default-range="14d">` sets dates.
- [filters](components/filters.md) `<dash-filters>` adds filter chips.
- [labeled select](components/labeled_select.md) Nest `select.form-select` in `label.dashboard-dropdown`.
- [tabs](components/tabs.md) `<dash-tabs>` switches views.
