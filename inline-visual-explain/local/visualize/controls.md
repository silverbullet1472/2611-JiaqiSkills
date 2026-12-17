# Pickers beside a Plot chart

Keep controls outside the mount so a redraw preserves focus and selection. Target external summaries by ID, e.g. `root.querySelector("#payment-summary")`. A broad selector like `[aria-live]` can match a tooltip after mounting. Listen on the control itself. Plot emits its own bubbling `input` events during inspection.

| Reader action | Smallest useful control |
| --- | --- |
| Filter to one value | A labeled [single choice](guide.md#shared-controls) with an All option |
| Compare groups | Put Breakdown beside the chart or related group. Default to None. |
| Change time interval | A single choice. Recompute buckets from the source. |
| Switch measures | Tabs or a segmented choice. Update labels, units and tips. |
| Inspect or hide a series | Use the chart's own tip and legend. |
| Pick dates or add a filter | Use the shared controls below when the installed version supports them. |

Breakdown changes how the selected chart draws the same filtered data. Keep the time buckets, overall totals, other charts and detail rows fixed. Restore the original chart on None.

- Unless asked otherwise, draw an additive trend as an area, then stack its disjoint parts when split. Stack bars within each period. Keep actual and target beside each other and split each separately.
- For unique people, if the two groups cover the population and their intersection is known per period, stack mobile only, both and desktop only. Subtract both from each group before adding the overlap once. Otherwise compare the overlapping groups separately.
- For rates, averages, percentiles, overlapping groups, signed comparisons or an explicit comparison request, use one line per group or grouped bars. Recompute each measure at the selected grain. Use facets only when separate panels are wanted.

## A native grouping example

Each order has exactly one region and one channel. Check each split against the weekly totals. This example stacks weekly bars. For a trend, use `Plot.areaY(rows, channels)` in place of `Plot.barY(rows, channels)`. Toggle a region and check the remaining height and each region’s own tooltip value.

```js
const rows = [
  {week:"W1", channel:"Web", region:"East", orders:9},
  {week:"W1", channel:"Store", region:"West", orders:4},
  {week:"W2", channel:"Web", region:"West", orders:12},
  {week:"W2", channel:"Store", region:"East", orders:5}
]
const group = document.createElement("div")
group.className = "viz-controls"
group.setAttribute("role", "group")
group.setAttribute("aria-label", "Breakdown")
group.textContent = "Breakdown"
host.before(group)
let split = ""
const options = () => {
  const channels = Plot.groupX({y:"sum"}, {
    x:"week", y:"orders", fill:split || Plot.designSystem.series[0], tip:true
  })
  return {
    color:{legend:Boolean(split)}, toggleSeries:Boolean(split),
    marks:[Plot.barY(rows, channels)]
  }
}
const view = Plot.mount(host, options())
function showSelection() {
  for (const button of group.children) {
    button.setAttribute("aria-pressed", String(button.value === split))
  }
}
for (const [key, label] of [["","None"], ["channel","Channel"], ["region","Region"]]) {
  const button = document.createElement("button")
  button.type = "button"
  button.className = "btn"
  button.value = key
  button.textContent = label
  button.onclick = () => {
    if (split === key) return
    split = key
    showSelection()
    view.update(options())
  }
  group.append(button)
}
showSelection()
```

Check that additive groups sum to the same total. Compute rates from counts and distinct counts from IDs at the chosen grain. The existing `mountChart` format has built-in Breakdown when supplied with the corresponding group data. Keep it on edits.
