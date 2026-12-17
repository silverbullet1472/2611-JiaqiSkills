function N(r,o,t){let e=new Intl.Locale(t),n=(e.getWeekInfo?.().firstDay??e.weekInfo?.firstDay??1)%7,i=new Date(r);i.setUTCMonth(i.getUTCMonth()+o,1);let s=(i.getUTCDay()-n+7)%7,a=new Date(i);a.setUTCMonth(a.getUTCMonth()+1,0);let l=Math.ceil((s+a.getUTCDate())/7)*7,d=Array.from({length:l},(h,u)=>{let m=new Date(i);return m.setUTCDate(1-s+u),m}),c=new Intl.DateTimeFormat(t,{year:"numeric",calendar:"gregory",month:"long",timeZone:"UTC"}).format(i);return{displayed:i,dates:d,title:c}}function U(r){if(typeof r!="string"||!/^\d{4}-\d{2}-\d{2}$/.test(r))return!1;let o=new Date(r);return Number.isFinite(+o)&&o.toISOString().slice(0,10)===r}function E(r){if(!r||typeof r!="object")return!1;let{start:o,end:t}=r;return U(o)&&U(t)&&o<=t}function j(r){let o={start:r.getAttribute("min"),end:r.getAttribute("max")};return E(o)?o:null}var W=864e5;function k(r,o,t){let e=Date.parse(r)+o*W;return t&&(e=Math.max(Date.parse(t.start),Math.min(e,Date.parse(t.end)))),new Date(e).toISOString().split("T")[0]}function A(r,o){let t=new Date(r+"-01");return t.setUTCMonth(t.getUTCMonth()+o),t.toISOString().split("T")[0].slice(0,-3)}function K(r){let o=r.lang||r.ownerDocument.documentElement.lang;try{return o?Intl.getCanonicalLocales(o)[0]:void 0}catch{return}}function v(r,o){return new Intl.DateTimeFormat(r,{...o,calendar:"gregory",timeZone:"UTC"})}function x(r,o){return v(o,{month:"short",day:"numeric",year:"numeric"}).formatRange(new Date(r.start),new Date(r.end))}function G(r,o,t){let e=new Date(r),n=e.getUTCDate();return e.setUTCMonth(e.getUTCMonth()+o+1,0),e.setUTCDate(Math.min(n,e.getUTCDate())),k(r,(+e-Date.parse(r))/W,t)}function R(r){let o=r.end.slice(0,7);return[...[7,14,28].map(t=>({key:t+"d",label:`Latest ${t} days`,start:k(r.end,1-t),end:r.end})),{key:"month-to-date",label:"Month to date",start:o+"-01",end:r.end},{key:"previous-month",label:"Previous month",start:A(o,-1)+"-01",end:k(o+"-01",-1)},{key:"all",label:"All available dates",...r}].filter(t=>E(t)&&t.start>=r.start&&t.end<=r.end)}function B(r,o,t=r.getAttribute("default-range")){if(r.getAttribute("mode")==="day")return{key:"latest",label:"Latest",start:o.end,end:o.end};let e=R(o);return e.find(n=>n.key===t)??e.at(-1)}function V(r,o,t){let e=r.createElement("button");return e.type="button",e.className="month-nav",e.dataset.action=o+"-month",e.setAttribute("aria-label",o==="previous"?"Previous month":"Next month"),e.disabled=t,e}function $(r,o){let{bounds:t,month:e,twoMonths:n,focusedDay:i,locale:s}=o,a=v(s,{dateStyle:"full"}),l=v(s,{weekday:"short"}),d=v(s,{day:"numeric"}),c=a.resolvedOptions().locale,h=t.start.slice(0,7),u=t.end.slice(0,7),m=r.createElement("div");m.className="months";let L=new Date(e+"-01");for(let y of n?[0,1]:[0]){let{dates:w,displayed:ie,title:z}=N(L,y,c),T=ie.toISOString().slice(0,7),C=r.createElement("section");C.className="month",C.setAttribute("aria-label",z);let M=r.createElement("div");M.className="month-header";let q=r.createElement("strong");q.textContent=z,M.append(y===0?V(r,"previous",T<=h):r.createElement("span"),q,!n||y===1?V(r,"next",T>=u):r.createElement("span"));let g=r.createElement("div");g.className="days",g.setAttribute("role","group"),g.setAttribute("aria-label",z);for(let S of w.slice(0,7)){let f=r.createElement("span");f.className="weekday",f.setAttribute("aria-hidden","true");let b=l.format(S);f.textContent=c.split("-")[0]==="en"?b.slice(0,2):b,g.append(f)}for(let[S,f]of w.entries()){let b=f.toISOString().slice(0,10);if(b.slice(0,7)<T){g.append(r.createElement("span"));continue}if(b.slice(0,7)>T)break;let p=r.createElement("button");p.type="button",p.className="day",p.dataset.date=b,p.dataset.weekdayIndex=String(S%7),p.textContent=d.format(f),p.setAttribute("aria-label",a.format(f)),p.disabled=b<t.start||b>t.end,p.tabIndex=!p.disabled&&b===i?0:-1,g.append(p)}C.append(M,g),m.append(C)}return m}function H(r,o,t=!1){for(let e of r.querySelectorAll("button[data-date]")){let n=e.dataset.date,i=n===o?.start,s=n===o?.end;e.toggleAttribute("data-in-range",!!o&&n>=o.start&&n<=o.end),e.toggleAttribute("data-range-start",i),e.toggleAttribute("data-range-end",s),t||e.setAttribute("aria-pressed",String(i||s))}}var _=`:host {
  display: inline-flex;
  color: var(--foreground, CanvasText);
  font: 400 14px/20px var(--font-sans, system-ui, sans-serif);
  inline-size: 14.5rem;
  max-inline-size: 100%;
  min-inline-size: 0;
}

:host([hidden]),
#panel[hidden],
#panel[data-view="presets"] footer {
  display: none;
}

button {
  box-sizing: border-box;
  padding: 0;
  border: 0;
  margin: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  font: inherit;
}

button:disabled {
  cursor: default;
}

button:focus-visible {
  outline: 2px solid var(--ring, Highlight);
  outline-offset: 2px;
}

.trigger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid
    var(--border, color-mix(in srgb, currentColor 14%, transparent));
  border-radius: 999px;
  background: var(--background, Canvas);
  inline-size: 100%;
  max-inline-size: 100%;
  min-block-size: 28px;
  padding-inline: 8px;
}

.trigger svg {
  flex: none;
}

.label {
  overflow: hidden;
  flex: 1;
  text-align: start;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trigger:hover:not(:disabled),
.trigger[aria-expanded="true"] {
  background: color-mix(in srgb, currentcolor 5%, var(--background, Canvas));
}

#panel {
  position: fixed;
  inset: auto;
  z-index: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  border: 1px solid
    var(--border, color-mix(in srgb, currentColor 14%, transparent));
  border-radius: var(--radius-2xl, 16px);
  margin: 0;
  background: var(--popover, Canvas);
  box-shadow: 0 4px 16px rgb(0 0 0 / 10%);
  color: var(--popover-foreground, CanvasText);
  font: inherit;
  max-block-size: min(
    calc(100dvh - 16px),
    max(16rem, var(--available, 100dvh))
  );
  max-inline-size: calc(100vw - 24px);
}

.content {
  overflow: auto;
  display: grid;
  padding: 4px;
  grid-template-columns: minmax(0, 1fr);
  overscroll-behavior: contain;
}

#panel[data-view="presets"] {
  border: 0;
  font-size: 13px;
  inline-size: 248px;
}

#panel[data-view="presets"] .choice {
  border-radius: var(--dashboard-date-preset-radius, 8px);
}

/* Space's muted token can be half-transparent, even over a selected row. */
button:disabled,
.caption,
.calendar-back,
.weekday,
.choice small {
  color: color-mix(in srgb, currentcolor, var(--muted-foreground, GrayText));
}

#coverage {
  padding: 10px 12px 2px;
}

.caption {
  font-size: 12px;
  line-height: 15px;
  overflow-wrap: anywhere;
}

.choice {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 8px;
  border-radius: 8px;
  line-height: 1.42857;
  min-block-size: 28px;
  text-align: start;
}

.choice small {
  display: block;
  font-size: 12px;
}

.choice::after {
  content: "";
  inline-size: 1em;
  margin-inline-start: auto;
  text-align: center;
}

.choice[data-action="custom"]::after {
  content: "\u203A" / "";
}

.choice[aria-pressed="true"]::after {
  content: "\u2713" / "";
}

footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  flex: none;
  padding: 8px;
  border-top: 1px solid
    var(--border, color-mix(in srgb, currentColor 12%, transparent));
}

footer .caption {
  overflow: auto;
  display: grid;
  align-items: center;
  flex: 1 0 8rem;
  padding: 0 4px;
  block-size: 2lh;
  min-inline-size: 0;
  white-space: pre-line;
}

.actions {
  display: flex;
  gap: 4px;
}

footer button {
  padding: 6px 11px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 500;
}

footer button[data-action="cancel"]:hover {
  background: color-mix(in srgb, currentcolor 8%, transparent);
}

footer button[data-action="apply"] {
  background: var(--popover-foreground, CanvasText);
  color: var(--popover, Canvas);
}

footer button:disabled {
  opacity: 0.45;
}

.choice[aria-pressed="true"],
.choice:hover,
.calendar-back:hover,
.month-nav:hover:enabled,
.day:where(:hover:enabled) {
  background: color-mix(in srgb, currentcolor 8%, transparent);
}

#panel[data-view="calendar"] {
  inline-size: 568px;
}

#panel[data-view="calendar"] .content {
  gap: 6px;
  padding: 0 14px 6px;
}

#panel[data-view="calendar"] .content > button {
  margin-top: 8px;
}

.calendar-back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 8px 5px 4px;
  border-radius: 8px;
  font-size: 12px;
  justify-self: start;
}

.months {
  display: grid;
  gap: 20px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.month {
  display: grid;
  align-content: start;
  gap: 6px;
}

.month-header {
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--popover, Canvas);
}

.month-header strong {
  font-weight: 500;
}

.month-nav,
.month-header > span {
  display: grid;
  border-radius: 10px;
  block-size: 32px;
  inline-size: 32px;
  place-items: center;
}

.calendar-back::before,
.month-nav::before {
  block-size: 6px;
  border-block-end: 1.5px solid currentcolor;
  border-inline-start: 1.5px solid currentcolor;
  content: "";
  inline-size: 6px;
  transform: rotate(45deg);
}

.calendar-back::before {
  margin-inline: 3px;
}

.month-nav[data-action="next-month"]::before {
  transform: rotate(-135deg);
}

.days {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  /* Reserve all six weeks, including in February. */
  grid-template-rows: 24px repeat(6, var(--day-height, 31px));
  row-gap: 2px;
}

.weekday,
.day {
  display: grid;
  place-items: center;
}

.weekday {
  overflow: hidden;
  font-size: 12px;
  min-inline-size: 0;
}

.day {
  border-radius: 8px;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
  scroll-margin-block-start: var(--nav-height, 32px);
}

.day[data-in-range] {
  border-radius: 0;
  background: var(
    --muted,
    color-mix(in srgb, currentColor 7%, var(--popover, Canvas))
  );
}

.month-nav:disabled,
.day:disabled {
  opacity: 0.42;
}

.day[data-range-start],
.day[data-range-end] {
  background: var(--popover-foreground, CanvasText);
  color: var(--popover, Canvas);
}

.day[data-range-start] {
  border-end-start-radius: 8px;
  border-start-start-radius: 8px;
}

.day[data-range-end] {
  border-end-end-radius: 8px;
  border-start-end-radius: 8px;
}

.month-nav:focus-visible,
.day:focus-visible,
.choice:focus-visible {
  outline-offset: -2px;
}

#panel[data-view="calendar"][data-single-month] {
  inline-size: 308px;
}

[data-single-month] .months {
  grid-template-columns: minmax(0, 1fr);
}

@media (hover: none) and (pointer: coarse) {
  .days {
    --day-height: 44px;
    --nav-height: 44px;
  }

  footer button,
  .trigger,
  .choice,
  .calendar-back,
  .month-nav {
    min-block-size: 44px;
  }
}
`;var re='<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/></svg>',ae='<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>';function I(r,o){return r<=o?{start:r,end:o}:{start:o,end:r}}function P(r,o){return r?.start===o?.start&&r?.end===o?.end}function Z(){if(customElements.get("dash-date-range"))return;class r extends HTMLElement{static observedAttributes=["mode","default-range","min","max","disabled","aria-label","lang","time-zone-label"];#d=this.attachShadow({mode:"open"});#e;#s;#i;#t;#n;#h;#r=null;#u=null;#v=null;#a=null;#o="";#l="";#p=null;#b=!1;constructor(){super(),this.#d.innerHTML='<style></style><button class="trigger" type="button" aria-haspopup="dialog" aria-expanded="false" aria-controls="panel">'+re+'<span class="label"></span>'+ae+'</button><div id="panel" role="dialog" aria-describedby="coverage" hidden><div class="caption" id="coverage"></div><div class="content"></div><footer><span class="caption" role="status"></span><div class="actions"><button type="button" data-action="cancel">Cancel</button><button type="button" data-action="apply">Apply</button></div></footer></div>',this.#d.querySelector("style").textContent=_,this.#e=this.#d.querySelector("button"),this.#s=this.#d.querySelector(".label"),this.#i=this.#d.querySelector("#panel"),this.#t=this.#i.querySelector(".content"),this.#n=this.#i.querySelector('[role="status"]'),this.#h=this.#i.querySelector('[data-action="apply"]'),typeof this.#i.showPopover=="function"&&(this.#i.popover="manual"),this.#e.addEventListener("click",()=>this.#p?this.#g(!0):this.#y()),this.#i.addEventListener("click",e=>this.#P(e)),this.addEventListener("keydown",e=>this.#O(e));let t=e=>{if(!this.#a)return;let n=this.#I(e);H(this.#t,I(this.#a,n?.dataset.date??this.#a),!0)};this.#i.addEventListener("pointerover",t),this.#i.addEventListener("pointerleave",t),this.#i.addEventListener("focusin",t),this.#t.addEventListener("focusin",()=>this.#R());for(let e of["bounds","value"]){if(!Object.hasOwn(this,e))continue;let n=Reflect.get(this,e);Reflect.deleteProperty(this,e),Reflect.set(this,e,n)}}connectedCallback(){this.#m()}disconnectedCallback(){this.#g(!1)}attributeChangedCallback(t,e,n){e!==n&&!this.#b&&this.#m()}get bounds(){return j(this)}set bounds(t){if(t!==null&&!E(t))throw new TypeError("Date bounds need ordered ISO reporting days.");t&&P(t,this.bounds)||!t&&!this.hasAttribute("min")&&!this.hasAttribute("max")||(this.#b=!0,t?(this.setAttribute("min",t.start),this.setAttribute("max",t.end)):(this.removeAttribute("min"),this.removeAttribute("max")),this.#b=!1,this.#m())}get#c(){return this.getAttribute("mode")==="day"}get#E(){return this.#c?"latest":this.getAttribute("default-range")??"all"}get isDefault(){return this.#r===null||this.#r===this.#E}get value(){let t=this.#v;return t&&{start:t.start,end:t.end}}set value(t){if(t!==null&&!E(t))throw new TypeError("A date range needs ordered ISO reporting days.");if(t&&this.#c&&t.start!==t.end)throw new RangeError("Single-day mode requires the same start and end.");let e=this.bounds;if(t&&e&&(t.start<e.start||t.end>e.end))throw new RangeError("The selected date range exceeds the available dates.");let n=!!this.#a&&!!t&&P(t,this.value);this.#r=t&&{start:t.start,end:t.end},this.#m(n)}get#f(){return K(this)}#x(t){let e=this.bounds;return e?t&&typeof t!="string"?t:B(this,e,t??void 0):null}#m(t=!1){let e=this.bounds;this.#c&&typeof this.#r=="string"&&(this.#r=null);let n=this.#r;if(n&&typeof n!="string"&&(this.#c&&n.start!==n.end||e&&(n.start<e.start||n.end>e.end))&&(this.#r=null),this.#v=this.#x(this.#r),!this.isConnected)return;let i=this.#v,s=i?x(i,this.#f):"No dates available",a=i?.label,l=a??s;i?.key==="latest"&&(l="Latest \xB7 "+s),i?.key==="all"&&(l="All \xB7 "+s),(i?.key==="month-to-date"||i?.key==="previous-month")&&(l=this.#B(i.end,"short")+" \xB7 "+a),this.#s.textContent=l;let d=this.#c?"Reporting date":"Date range",c=this.getAttribute("aria-label")||d,h=this.getAttribute("time-zone-label"),u=(a?a+", ":"")+s+(h?", "+h:"");this.#e.title=u,this.#e.setAttribute("aria-label",c+", "+u),this.#i.setAttribute("aria-label","Choose "+(this.getAttribute("aria-label")||(this.#c?"reporting date":"reporting date range"))),this.#e.disabled=!e||this.hasAttribute("disabled"),t||this.#g(this.#d.activeElement!==null&&!this.#e.disabled)}#y(){if(this.#e.disabled||!this.bounds)return;let t=this.getAttribute("time-zone-label");this.#i.querySelector("#coverage").textContent="Available "+x(this.bounds,this.#f)+(t?" \xB7 "+t:""),this.#p=new AbortController;let{signal:e}=this.#p;this.#e.setAttribute("aria-expanded","true"),this.#i.hidden=!1,this.#i.showPopover?.(),this.#c?this.#D():this.#C(),this.ownerDocument.addEventListener("pointerdown",n=>{n.composedPath().includes(this)||this.#g(!1)},{capture:!0,signal:e}),this.ownerDocument.addEventListener("focusin",n=>{n.composedPath().includes(this)||this.#g(!1)},{signal:e}),this.ownerDocument.addEventListener("scroll",this.#T,{capture:!0,passive:!0,signal:e}),this.ownerDocument.defaultView?.addEventListener("resize",this.#H,{passive:!0,signal:e}),this.ownerDocument.defaultView?.addEventListener("blur",()=>this.#g(!1),{signal:e})}#g(t){this.#p&&(this.#u=null,this.#p.abort(),this.#p=null,this.#a=null,this.#i.isConnected&&this.#i.hidePopover?.(),this.#i.hidden=!0,this.#e.setAttribute("aria-expanded","false"),t&&this.isConnected&&this.#e.focus({preventScroll:!0}))}#T=()=>{let t=this.ownerDocument.defaultView;if(!t||this.#i.hidden)return;let e=this.#e.getBoundingClientRect(),n=e.bottom+7,i=e.top-7,s=t.innerHeight-8-n,a=i-8;this.#i.style.setProperty("--available",Math.max(s,a)+"px");let l=this.#i.getBoundingClientRect(),d=s>=a?n:i-l.height,c=(h,u)=>Math.max(8,Math.min(h,u-8))+"px";this.#i.style.left=c(e.left,t.innerWidth-l.width),this.#i.style.top=c(d,t.innerHeight-l.height)};#R(){let t=this.#d.activeElement;if(!t||!this.#t.contains(t))return;let e=t.getBoundingClientRect(),n=this.#t.getBoundingClientRect(),s=(t.matches(".day")?t.closest(".month")?.querySelector(".month-header"):null)?.getBoundingClientRect().bottom??n.top;this.#t.scrollTop+=Math.min(0,e.top-s)+Math.max(0,e.bottom-n.bottom)}get#L(){let t=this.bounds;return!this.#c&&t.start.slice(0,7)!==t.end.slice(0,7)&&this.ownerDocument.defaultView.matchMedia("(min-width: 621px)").matches}#H=()=>{if(this.#i.dataset.view==="calendar"&&this.#i.hasAttribute("data-single-month")===this.#L){let t=this.#d.activeElement;this.#o=this.#z(this.#l),this.#w(t instanceof HTMLButtonElement?t.dataset.action:void 0)}else this.#T(),this.#R()};#B(t,e){return v(this.#f,{month:e,year:"numeric"}).format(new Date(t))}#C(t=!1){let e=this.bounds;this.#a=null,this.#i.dataset.view="presets",this.#t.replaceChildren(),this.#t.scrollTop=0;for(let i of R(e)){let s=i.key==="previous-month",a=this.#k(s?this.#B(i.end,"long"):i.label,s||i.key==="all"?void 0:x(i,this.#f));a.title=(s?i.label+" \xB7 ":"")+x(i,this.#f),a.dataset.preset=i.key,a.setAttribute("aria-pressed",String(i.key===this.#v?.key)),this.#t.append(a)}let n=this.#k("Custom range\u2026");n.dataset.action="custom",n.setAttribute("aria-pressed",String(!this.#v?.key)),this.#t.append(n),this.#T(),(t?n:this.#t.querySelector('[aria-pressed="true"]')??n).focus({preventScroll:!0})}#k(t,e){let n=this.ownerDocument.createElement("button");n.type="button",n.className="choice";let i=this.ownerDocument.createElement("span");if(i.textContent=t,e){let s=this.ownerDocument.createElement("small");s.textContent=e,i.append(s)}return n.append(i),n}#z(t){let e=t.slice(0,7);return this.#L&&e>this.bounds.start.slice(0,7)?A(e,-1):e}#D(){this.#u=this.#r,this.#t.scrollTop=0,this.#l=this.#x(this.#u).end,this.#o=this.#z(this.#l),this.#w()}#w(t){let e=this.#L;this.#i.dataset.view="calendar",this.#i.toggleAttribute("data-single-month",!e);let n;if(this.#c){let s=B(this,this.bounds);n=this.#k("Follow latest",x(s,this.#f)),n.dataset.action="latest"}else n=this.ownerDocument.createElement("button"),n.type="button",n.className="calendar-back",n.dataset.action="back",n.textContent="Date ranges";if(this.#t.replaceChildren(n,$(this.ownerDocument,{bounds:this.bounds,twoMonths:e,month:this.#o,focusedDay:this.#l,locale:this.#f})),this.#A(),this.#T(),this.#d.activeElement?.closest("footer"))return;((t?this.#t.querySelector('[data-action="'+t+'"]:enabled'):null)??this.#t.querySelector('.day[tabindex="0"]')).focus({preventScroll:!0})}#A(){let t=this.#x(this.#u);this.#t.querySelector('[data-action="latest"]')?.setAttribute("aria-pressed",String(t.key==="latest"));let e=this.#a?I(this.#a,this.#a):!this.#c&&t.key?null:t;H(this.#t,e),this.#h.disabled=!e||!!this.#a||!!t.key;let n=this.#c?t.key?"Latest \xB7 ":"Fixed \xB7 ":"";this.#n.textContent=e?n+x(e,this.#f)+(this.#a?`
Select an end date.`:""):"Select a start date."}#M(t){let e=this.#t.querySelector('.day[tabindex="0"]');e&&(e.tabIndex=-1),t.tabIndex=0,t.focus({preventScroll:!0})}#S(t){let e=this.#r??this.#E,n=t??this.#E,i=typeof e=="string"||typeof n=="string"?e!==n:!P(e,n);this.#g(!0),this.#r=t,this.#m(),i&&this.dispatchEvent(new Event("change",{bubbles:!0,composed:!0}))}#I(t){return t.target instanceof Element?t.target.closest("button[data-date]:not(:disabled)"):null}#P(t){let e=t.target instanceof Element?t.target.closest("button"):null;if(!e||e.disabled)return;let{action:n,date:i,preset:s}=e.dataset;n==="apply"?this.#S(this.#u):n==="cancel"?this.#g(!0):n==="custom"?this.#D():n==="latest"?this.#S(null):s?this.#S(s):n==="back"?this.#C(!0):n==="previous-month"||n==="next-month"?(this.#o=A(this.#o,n==="previous-month"?-1:1),this.#l=this.#o===this.bounds.start.slice(0,7)?this.bounds.start:this.#o+"-01",this.#w(n)):i&&(this.#l=i,this.#c||this.#a?(this.#u=I(this.#a??i,i),this.#a=null):this.#a=i,this.#A(),this.#M(e))}#O(t){if(!this.#p)return;if(t.key==="Escape"){t.preventDefault(),t.stopPropagation(),this.#g(!0);return}let e=t.composedPath()[0];if(!(e instanceof HTMLButtonElement))return;if(e.classList.contains("choice")){let d=Array.from(this.#i.querySelectorAll(".choice")),c=d.indexOf(e),h;switch(t.key){case"Home":h=0;break;case"End":h=d.length-1;break;case"ArrowUp":h=(c+d.length-1)%d.length;break;case"ArrowDown":h=(c+1)%d.length;break;default:return}t.preventDefault(),d[h].focus({preventScroll:!0});return}let n=e.matches("button[data-date]:not(:disabled)")?e:null;if(!n)return;let i=Number(n.dataset.weekdayIndex),s={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7,Home:-i,End:6-i},a=t.key==="PageUp"?-1:t.key==="PageDown"?1:0;if(!a&&!Object.hasOwn(s,t.key))return;t.preventDefault(),this.#l=a?G(n.dataset.date,a*(t.shiftKey?12:1),this.bounds):k(n.dataset.date,s[t.key],this.bounds);let l=this.#i.querySelector('[data-date="'+this.#l+'"]');if(l)this.#M(l);else{let d=this.#l.slice(0,7);this.#o=d<this.#o?d:this.#z(this.#l),this.#w()}}}customElements.define("dash-date-range",r)}Z();var J=`:host,
.chips {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  max-inline-size: 100%;
  min-inline-size: 0;
}

:host {
  color: var(--foreground, CanvasText);
  font: 400 14px/20px var(--font-sans, system-ui, sans-serif);
}

:host([hidden]),
[hidden],
.chips:empty {
  display: none;
}

button,
select {
  box-sizing: border-box;
  color: inherit;
  cursor: pointer;
  font: inherit;
}

button {
  padding: 0;
  border: 0;
  background: transparent;
}

button:focus-visible,
.dimension:has(select:focus-visible) {
  outline: 2px solid var(--ring, Highlight);
  outline-offset: 2px;
}

button:disabled,
select:disabled {
  cursor: default;
}

.add {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--muted-foreground, GrayText);
  min-block-size: 28px;
  padding-inline: 8px;
}

button.add::before {
  width: 16px;
  height: 16px;
  background:
    linear-gradient(currentcolor, currentcolor) center / 11px 1.5px no-repeat,
    linear-gradient(currentcolor, currentcolor) center / 1.5px 11px no-repeat;
  content: "";
}

.add:not(:disabled),
:host(:not([disabled])) .name,
small {
  color: color-mix(in srgb, currentcolor, var(--muted-foreground, GrayText));
}

.add:is(:hover, [aria-expanded="true"]):not(:disabled),
.chip:hover {
  background: color-mix(
    in srgb,
    var(--foreground, CanvasText) 5%,
    var(--background, Canvas)
  );
}

.add:is(:hover, [aria-expanded="true"]):not(:disabled) {
  color: var(--foreground, CanvasText);
}

.add:disabled {
  opacity: 0.45;
}

.add[hidden] {
  display: none;
}

.chip {
  display: inline-flex;
  align-items: center;
  box-sizing: border-box;
  border: 1px solid var(--border, ButtonBorder);
  border-radius: 999px;
  background: var(--background, Canvas);
  max-inline-size: 100%;
  min-block-size: 28px;
  min-inline-size: 0;
}

.dimension {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 8px 2px 0;
  border-radius: 6px;
  min-inline-size: 0;
}

.dimension::after {
  flex: none;
  width: 5px;
  height: 5px;
  border: solid currentcolor;
  border-width: 0 1.4px 1.4px 0;
  margin: -2px 2px 0 1px;
  content: "";
  transform: rotate(45deg);
}

.dimension select {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
}

.name,
.selected {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.name {
  color: var(--muted-foreground, GrayText);
}

.remove {
  display: grid;
  flex: none;
  width: 28px;
  min-height: 26px;
  border-radius: 50%;
  place-items: center;
}

.remove > * {
  grid-area: 1 / 1;
}

.remove span {
  font-size: 20px;
  line-height: 1;
  visibility: hidden;
}

.chip:is(:hover, :focus-within) .remove svg {
  visibility: hidden;
}

.chip:is(:hover, :focus-within) .remove span {
  visibility: visible;
}

.chooser {
  position: fixed;
  inset: auto;
  overflow: auto;
  width: min(260px, calc(100vw - 16px));
  height: auto; /* WebKit stretches a fit-content grid popover to its maximum. */
  max-height: calc(100dvh - 16px);
  box-sizing: border-box;
  padding: 4px;
  border: 1px solid var(--border, ButtonBorder);
  border-radius: var(--radius-xl, 12px);
  margin: 0;
  background: var(--popover, var(--background, Canvas));
  box-shadow: 0 4px 16px rgb(0 0 0 / 10%);
  color: var(--foreground, CanvasText);
}

.chooser:popover-open {
  display: grid;
}

.choice {
  display: grid;
  gap: 1px;
  padding: 5px 9px;
  border-radius: 8px;
  overflow-wrap: anywhere;
  text-align: start;
}

.choice:is(:hover, :focus-visible) {
  background: var(--secondary, ButtonFace);
}

.choice:focus-visible {
  outline-offset: -2px;
}

small {
  font-size: 12px;
  line-height: 16px;
}

@media (pointer: coarse) {
  .add,
  .chip,
  .dimension,
  .remove {
    min-height: 44px;
  }

  .remove {
    min-width: 36px;
  }

  .remove svg {
    visibility: hidden;
  }

  .remove span {
    visibility: visible;
  }
}

@media (forced-colors: active) {
  .dimension select {
    position: static;
    width: auto;
    height: auto;
    opacity: 1;
  }

  .selected,
  .dimension::after {
    display: none;
  }
}
`;function D(r,o){if(typeof r!="string"||!r.trim())throw new TypeError("A Dashboard filter needs a nonempty "+o+".");return r}function O(r,o){if(new Set(r).size!==r.length)throw new TypeError("Duplicate filter "+o+".")}function X(r){if(!Array.isArray(r))throw new TypeError("Filter items must be an array.");let o=Array.from(r,t=>{if(!t||!Array.isArray(t.options)||!Array.isArray(t.blockIds)||!t.blockIds.length)throw new TypeError("A filter needs options and at least one target block.");let e=Array.from(t.options,i=>({value:D(i?.value,"option value"),label:D(i?.label,"option label")})),n=Array.from(t.blockIds,i=>D(i,"target block ID"));return O(e.map(i=>i.value),"option values"),O(n,"target block IDs"),{id:D(t.id,"ID"),label:D(t.label,"label"),options:e,blockIds:n}});return O(o.map(t=>t.id),"IDs"),o}function le(r,o){let t=r.getElementById(o);if(!t)return o;let e=(t.getAttribute("aria-labelledby")??"").split(/\s+/).map(n=>r.getElementById(n)?.textContent?.trim()).filter(Boolean).join(" ");return t.getAttribute("heading")?.trim()||e||t.getAttribute("aria-label")?.trim()||t.querySelector("h1,h2,h3,h4,h5,h6")?.textContent?.trim()||o}function F(r,o,t){let e=r.createElement("button");return e.type="button",e.className=t,e.textContent=o,e}function Y(){if(customElements.get("dash-filters"))return;class r extends HTMLElement{static observedAttributes=["disabled","hidden"];#d=this.attachShadow({mode:"open"});#e=[];#s=new Map;#i=this.ownerDocument.createElement("span");#t=F(this.ownerDocument,"Add filter","add");#n=this.ownerDocument.createElement("div");#h=null;#r=null;constructor(){super();let t=this.ownerDocument,e=t.createElement("style");e.textContent=J,this.#i.className="chips",this.#n.className="chooser",this.#n.id="fields",this.#n.setAttribute("role","dialog"),this.#n.setAttribute("aria-label","Add a chart filter"),this.#d.append(e,this.#i,this.#t,this.#n),typeof this.#n.showPopover=="function"&&"popoverTargetElement"in this.#t?(this.#n.popover="auto",this.#t.popoverTargetElement=this.#n,this.#t.setAttribute("aria-haspopup","dialog"),this.#t.setAttribute("aria-controls","fields"),this.#t.setAttribute("aria-expanded","false"),this.#n.addEventListener("beforetoggle",n=>{n.newState==="open"&&this.#o()}),this.#n.addEventListener("toggle",()=>this.#m()),this.addEventListener("keydown",n=>{let i=n.composedPath();this.#n.matches(":popover-open")&&(i.includes(this.#n)||i.includes(this.#t))&&this.#g(n)})):(this.#t.hidden=!0,this.#n.hidden=!0,this.#h=t.createElement("select"),this.#h.className="add",this.#h.setAttribute("aria-label","Add filter"),this.#d.append(this.#h)),this.#d.addEventListener("change",n=>{let i=n.target;i instanceof HTMLSelectElement&&(n.stopPropagation(),i===this.#h?this.#c(i.value):this.#E(i))}),this.#d.addEventListener("click",n=>{let i=n.target instanceof Element?n.target.closest("button[data-field]"):null;!(i instanceof HTMLButtonElement)||i.disabled||(i.classList.contains("remove")?this.#f(i):this.#c(i.dataset.field))});for(let n of["items","value"]){if(!Object.hasOwn(this,n))continue;let i=Reflect.get(this,n);Reflect.deleteProperty(this,n),Reflect.set(this,n,i)}}connectedCallback(){this.#b()}disconnectedCallback(){this.#r?.abort()}attributeChangedCallback(t,e,n){e!==n&&this.isConnected&&this.#b()}get items(){return X(this.#e)}set items(t){let e=X(t);if(JSON.stringify(e)!==JSON.stringify(this.#e)){this.#e=e;for(let[n,i]of this.#s){let s=this.#u(n);s?.options.length?i!==null&&!s.options.some(a=>a.value===i)&&this.#s.set(n,null):this.#s.delete(n)}this.isConnected&&this.#b()}}get value(){let t=Object.create(null);for(let[e,n]of this.#s)n!==null&&(t[e]=n);return t}set value(t){if(!t||typeof t!="object"||Array.isArray(t))throw new TypeError("Filter values must be an object.");let e=Object.entries(t);for(let[i,s]of e)if(!this.#u(i)?.options.some(a=>a.value===s))throw new RangeError("Filter values must come from the declared options.");let n=this.value;if(!(Object.keys(n).length===e.length&&e.every(([i,s])=>Object.hasOwn(n,i)&&n[i]===s))){for(let i of this.#s.keys())this.#s.set(i,null);for(let[i,s]of e)this.#s.set(i,s);this.isConnected&&this.#b()}}#u(t){return this.#e.find(e=>e.id===t)}#v(){return this.#e.filter(t=>!this.#s.has(t.id)&&t.options.length)}#a(t){return t.blockIds.map(e=>le(this.ownerDocument,e)).join(", ")}#o(){let t=this.ownerDocument;this.#n.replaceChildren(...this.#v().map((e,n)=>{let i=F(t,"","choice");i.dataset.field=e.id,i.setAttribute("aria-label",e.label);let s=t.createElement("span");s.textContent=e.label;let a=t.createElement("small");return a.id="scope-"+n,a.textContent=this.#a(e),i.setAttribute("aria-describedby",a.id),i.append(s,a),i}))}#l(t,e){let n=this.ownerDocument,i=n.createElement("span");i.className="chip";let s=n.createElement("label");s.className="dimension";let a=n.createElement("span");a.className="name",a.textContent=t.label;let l=n.createElement("select");l.dataset.field=t.id,l.setAttribute("aria-label",t.label),l.title=this.#a(t),l.append(new Option("All",""));for(let h of t.options)l.append(new Option(h.label,h.value));l.value=e??"";let d=n.createElement("span");d.className="selected",d.textContent=l.selectedOptions[0].label,s.append(a,d,l);let c=F(n,"","remove");return c.innerHTML='<svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.05" stroke-linecap="round"><path d="M2 4h12M4 8h8M6 12h4"/></svg><span aria-hidden="true">\xD7</span>',c.dataset.field=t.id,c.setAttribute("aria-label","Remove "+t.label+" filter"),c.disabled=l.disabled=this.hasAttribute("disabled"),i.append(c,s),this.#i.append(i),{remove:c,select:l}}#p(){this.#n.isConnected&&this.#n.popover&&this.#n.hidePopover();let t=this.#v();this.#t.disabled=this.hasAttribute("disabled")||!t.length,this.#h&&(this.#h.disabled=this.#t.disabled,this.#h.replaceChildren(new Option("Add filter",""),...t.map(e=>new Option(e.label+" \xB7 "+this.#a(e),e.id))))}#b(){let t=this.#d.activeElement,e=t?.getAttribute("data-field");this.#p();let n=this.#h??this.#t;this.#i.replaceChildren();for(let[i,s]of this.#s){let{remove:a,select:l}=this.#l(this.#u(i),s);i===e&&(n=t instanceof HTMLButtonElement?a:l)}e&&!n.disabled&&n.focus({preventScroll:!0})}#c(t){let e=this.#u(t);!e?.options.length||this.#s.has(t)||this.hasAttribute("disabled")||(this.#s.set(t,null),this.#p(),this.#l(e,null).select.focus({preventScroll:!0}))}#E(t){let e=t.dataset.field,n=t.value||null,i=this.#u(e);if(!(!i||!this.#s.has(e)||this.hasAttribute("disabled"))){if(!t.selectedOptions.length||n!==null&&!i.options.some(s=>s.value===n)){t.value=this.#s.get(e)??"";return}this.#s.get(e)!==n&&(this.#s.set(e,n),t.parentElement.querySelector(".selected").textContent=t.selectedOptions[0].label,this.#x(i,n))}}#f(t){let e=t.dataset.field,n=this.#u(e);if(!n||!this.#s.has(e)||this.hasAttribute("disabled"))return;let i=this.#s.get(e)!==null;this.#s.delete(e),t.parentElement.remove(),this.#p(),(this.#h??this.#t).focus({preventScroll:!0}),i&&this.#x(n,null)}#x(t,e){this.dispatchEvent(new CustomEvent("change",{bubbles:!0,composed:!0,detail:{id:t.id,value:e,blockIds:[...t.blockIds]}}))}#m(){this.#r?.abort(),this.#r=null;let t=this.#n.matches(":popover-open");if(this.#t.setAttribute("aria-expanded",String(t)),!t)return;if(!this.ownerDocument.hasFocus()){this.#n.hidePopover();return}this.#r=new AbortController;let{signal:e}=this.#r;this.#y(),this.#n.querySelector("button")?.focus({preventScroll:!0}),this.ownerDocument.addEventListener("focusin",n=>{let i=n.composedPath();!i.includes(this.#n)&&!i.includes(this.#t)&&this.#n.matches(":popover-open")&&this.#n.hidePopover()},{signal:e}),this.ownerDocument.addEventListener("scroll",this.#y,{capture:!0,passive:!0,signal:e}),this.ownerDocument.defaultView?.addEventListener("resize",this.#y,{passive:!0,signal:e}),this.ownerDocument.defaultView?.addEventListener("blur",()=>{this.#n.isConnected&&this.#n.matches(":popover-open")&&this.#n.hidePopover()},{signal:e})}#y=()=>{let t=this.ownerDocument.defaultView;if(!t)return;let e=this.#t.getBoundingClientRect(),n=this.#n.getBoundingClientRect(),i=e.bottom+6,s=i+n.height<=t.innerHeight-8?i:e.top-n.height-6;this.#n.style.left=Math.max(8,Math.min(e.left,t.innerWidth-n.width-8))+"px",this.#n.style.top=Math.max(8,s)+"px"};#g(t){if(t.key==="Escape"){t.preventDefault(),t.stopPropagation(),this.#n.matches(":popover-open")&&this.#n.hidePopover(),this.#t.focus({preventScroll:!0});return}let e=Array.from(this.#n.querySelectorAll("button")),n=e.indexOf(this.#d.activeElement);if(n<0)return;let i;switch(t.key){case"Home":i=0;break;case"End":i=e.length-1;break;case"ArrowUp":i=(n+e.length-1)%e.length;break;case"ArrowDown":i=(n+1)%e.length;break;default:return}t.preventDefault(),e[i].focus()}}customElements.define("dash-filters",r)}Y();var Q=`/* Shared by chart headers and Dashboard's existing labeled single selects. */
/* prettier-ignore */
:is(.dashboard-dropdown, .field, label:has(> select.form-select)):has(
  > select:not([multiple], [size]:not([size="1"]))
) {
  --select-height: var(--dashboard-filter-height, 28px);
  --select-highlight: var(
    --color-background-secondary-ghost-hover,
    light-dark(rgb(0 0 0 / 5%), rgb(255 255 255 / 10%))
  );
  /* Leave one pixel beyond the caption clamp. At fractional zoom, rounding
     down by even a fraction of a pixel can replace the last letters with \u2026 */
  --select-reserve: 4em;
  --select-min: calc(var(--select-reserve) - var(--select-gap, 8px) + 1px);

  position: relative;
  overflow: clip;
  display: inline-flex;
  flex-direction: row;
  align-items: center;
  gap: var(--select-gap, 8px);
  box-sizing: border-box;
  padding: 0 6px 0 10px;
  border: 1px solid var(--border, ButtonBorder);
  border-radius: 999px;
  background: var(--secondary, var(--background, Canvas));
  color: var(--foreground, CanvasText);
  font-size: 14px;
  font-weight: 400;
  inline-size: fit-content;
  justify-self: start;
  line-height: 20px;
  max-inline-size: 100%;
  min-block-size: var(--select-height);
  min-inline-size: 0;
  user-select: none;

  &:has(> select:enabled) {
    --select-caption: color-mix(
      in srgb,
      currentcolor,
      var(--muted-foreground, GrayText)
    );

    cursor: pointer;
  }

  & > :is(span, label) {
    overflow: hidden;
    flex: none;
    color: var(
      --select-label-color,
      var(--select-caption, var(--muted-foreground, GrayText))
    );
    max-inline-size: var(
      --select-label-max,
      calc(100% - var(--select-reserve))
    );
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @media (hover: hover) {
    &:has(> select:enabled):hover {
      background: var(--select-highlight);
    }
  }

  &:has(> select:open) {
    background: var(--select-highlight);
  }

  &:has(> select:disabled) {
    opacity: 0.4;

    & > select {
      opacity: 1;
    }
  }

  &:has(> select:focus-visible) {
    outline: 2px solid var(--ring, Highlight);
  }

  & > select {
    flex: 0 1 auto;
    box-sizing: border-box;
    padding: 0;
    border: 0;
    border-radius: 0;
    margin: 0;
    background: transparent;
    box-shadow: none;
    color: inherit;
    field-sizing: content;
    font: inherit;
    font-size: var(--select-font-size, inherit);
    inline-size: var(--select-width, auto);
    max-inline-size: 100%;
    min-block-size: calc(var(--select-height) - 2px);
  }

  & > select:enabled {
    cursor: pointer;
  }

  & > select:focus-visible {
    box-shadow: none;
    outline: none;
  }

  @media (pointer: coarse) {
    --select-height: 44px;
  }

  @supports not (appearance: base-select) {
    /* The select itself must receive taps on the caption. Its transparent
       padding extends under the label without moving the selected text. */
    --select-reach: 10rem;

    & > :is(label, span) {
      max-inline-size: var(
        --select-label-max,
        min(
          calc(100% - var(--select-reserve)),
          calc(var(--select-reach) - 12px - var(--select-gap, 8px))
        )
      );
      pointer-events: none;
    }

    & > select {
      box-sizing: content-box;
      appearance: none;
      margin-inline: calc(-1 * var(--select-reach)) -6px;
      max-inline-size: none;
      /* The 30px end padding and -6px margin already contribute 24px. */
      min-inline-size: var(--select-width, calc(var(--select-min) - 24px));
      padding-inline: var(--select-reach) 30px;
      text-overflow: ellipsis;
    }

    &::after {
      position: absolute;
      top: 50%;
      border: solid currentcolor;
      border-width: 0 1px 1px 0;
      margin-top: -5px;
      block-size: 6px;
      color: var(--muted-foreground, GrayText);
      content: "";
      inline-size: 6px;
      inset-inline-end: 12px;
      pointer-events: none;
      transform: rotate(45deg);
    }
  }

  /* stylelint-disable declaration-property-value-no-unknown, selector-pseudo-element-no-unknown -- Customizable select is feature detected below. */
  @supports (appearance: base-select) {
    --select-menu-radius: var(--radius-2xl, 16px);
    --select-menu-gutter: 4px;

    anchor-name: --labeled-select;
    anchor-scope: --labeled-select;

    & > select {
      position: static;
      display: -webkit-box;
      appearance: base-select;
      -webkit-box-orient: vertical;
      line-break: anywhere;
      -webkit-line-clamp: 1;
      line-height: calc(var(--select-height) - 2px);
      min-inline-size: var(--select-width, var(--select-min));
      padding-inline-end: 24px;
    }

    & > select::before {
      position: absolute;
      inset: -1px;
      border-radius: 999px;
      content: "";
    }

    & > select::picker-icon {
      position: absolute;
      top: 50%;
      border: solid currentcolor;
      border-width: 0 1px 1px 0;
      margin: -5px 0 0;
      block-size: 6px;
      color: var(--muted-foreground, GrayText);
      content: "";
      inline-size: 6px;
      inset-inline-end: 12px;
      transform: rotate(45deg);
    }

    & > select::picker(select) {
      /* The app's overlay ring and shadow both include a hairline. */
      --select-menu-edge: 0 0 0 0.5px var(--border, ButtonBorder);

      inset: auto;
      overflow: auto;
      box-sizing: border-box;
      padding: var(--select-menu-gutter);
      border: 0;
      border-radius: var(--select-menu-radius);
      appearance: base-select;
      backdrop-filter: blur(8px);
      background: color-mix(in oklab, var(--popover, Canvas) 90%, transparent);
      box-shadow:
        var(--select-menu-edge),
        var(--select-menu-edge),
        0 8px 16px -4px rgb(0 0 0 / 12%);
      color: var(--popover-foreground, CanvasText);
      font: inherit;
      font-size: 14px;
      justify-self: end;
      line-break: auto;
      margin-block: 5px;
      max-block-size: min(18rem, 50dvh);
      max-inline-size: calc(100vw - 16px);
      min-inline-size: min(calc(100vw - 16px), max(180px, anchor-size(inline)));
      overflow-wrap: anywhere;
      position-anchor: --labeled-select;
      position-area: block-end span-inline-start;
      position-try-fallbacks: flip-block, flip-inline;
    }

    & > select::picker(select),
    & option {
      /* stylelint-disable-next-line property-no-unknown -- Match the host's corner shape when supported. */
      corner-shape: var(--corner-shape, round);
    }

    & option {
      display: flex;
      align-items: center;
      gap: 8px;
      box-sizing: border-box;
      padding: 5px 8px;
      border-radius: calc(var(--select-menu-radius) - var(--select-menu-gutter));
      background: transparent;
      font: inherit;
      font-size: 13px;
      line-height: 20px;
      min-block-size: 31px;

      @media (pointer: coarse) {
        padding: 6px 12px;
        font-size: 14px;
        min-block-size: 40px;
      }
    }

    & option:enabled:is(:hover, :focus-visible) {
      background-color: var(--select-highlight);
      color: var(--popover-foreground, CanvasText);
    }

    & option:focus-visible {
      outline: 2px solid transparent;
      outline-offset: -2px;
    }

    & option::checkmark {
      order: 1;
      margin-inline-start: auto;

      @container style(--checkmark-image) {
        flex: none;
        background-color: currentcolor;
        block-size: 18px;
        content: "";
        forced-color-adjust: none;
        inline-size: 18px;
        mask: var(--checkmark-image) center / contain no-repeat;
      }
    }

    @media (prefers-reduced-motion: no-preference) {
      & > select::picker(select) {
        transform-origin: top right;
        transition:
          opacity 120ms ease-out,
          transform 120ms ease-out,
          display 120ms allow-discrete,
          overlay 120ms allow-discrete;
      }

      & > select:not(:open)::picker(select) {
        opacity: 0;
        pointer-events: none;
        transform: translateY(-2px) scale(0.98);
      }

      @starting-style {
        & > select:open::picker(select) {
          opacity: 0;
          transform: translateY(-2px) scale(0.98);
        }
      }
    }
  }
}

/* stylelint-enable declaration-property-value-no-unknown, selector-pseudo-element-no-unknown */
`;function ee(r){let o=new WeakMap,t=["pointerdown","focusin","keydown","change"];function e(n){if(!(n.target instanceof Element))return;let i=n.target.closest("select");if(!i||i.multiple||i.size>1||i.disabled)return;let s=i.parentElement;if(!s?.matches(".dashboard-dropdown, .field, label:has(> select.form-select)")||r===document&&!s.closest(".visualize-controls, .dashboard-page")||!matchMedia("(prefers-reduced-motion: no-preference)").matches)return;if(n.type!=="change"){o.set(s,s.getBoundingClientRect().width);return}let a=o.get(s);for(let c of s.getAnimations({subtree:!0}))c.id==="labeled-select"&&c.cancel();let l=s.getBoundingClientRect().width;o.set(s,l);let d={id:"labeled-select",duration:220,easing:"ease-out"};a&&l&&a!==l&&s.animate([{inlineSize:a+"px"},{inlineSize:l+"px"}],d),i.animate([{color:"transparent"},{color:getComputedStyle(i).color}],d)}for(let n of t)r.addEventListener(n,e,!0);return()=>{for(let n of t)r.removeEventListener(n,e,!0)}}if(!document.head.querySelector("style[data-visualize-labeled-select]")){let r=document.createElement("style");r.dataset.visualizeLabeledSelect="",r.textContent=`:where(.visualize-controls, .dashboard-page) { ${Q} }`,document.head.append(r),ee(document)}var te=`dash-tabs {
  display: block;
  min-width: 0;
}

dash-tabs[hidden] {
  display: none;
}

:where(dash-tabs) > :is(.nav-pills, .nav-underline) {
  --tab-caption: color-mix(
    in srgb,
    currentcolor,
    var(--muted-foreground, GrayText)
  );
}

/* Pills belong to the host stylesheet. Adjust its muted token without
   overriding authored button colors or styling unrelated navigation. */
:where(dash-tabs > .nav-pills > button[aria-selected="false"]) {
  --muted-foreground: var(--tab-caption);
}

:where(dash-tabs) > .nav-underline {
  display: flex;
  align-items: stretch;
  gap: 24px;
  border-block-end: 1px solid var(--border);
  overflow-x: auto;
}

:where([data-dashboard-view]) dash-tabs[variant="underline"] {
  --dashboard-tab-divider: var(
    --color-token-border,
    color-mix(in srgb, var(--foreground, CanvasText) 8%, transparent)
  );

  /* Anchor the label cap to the full row so adding arrows cannot shrink it. */
  container-type: inline-size;
}

:where([data-dashboard-view] dash-tabs) > .nav-underline {
  --tab-caption: var(
    --color-token-description-foreground,
    color-mix(
      in srgb,
      var(--foreground, CanvasText) 62%,
      var(--background, Canvas)
    )
  );

  border-block-end-color: var(--dashboard-tab-divider);
  scrollbar-width: none;
}

:where([data-dashboard-view] dash-tabs) > .nav-underline::-webkit-scrollbar {
  display: none;
}

:where([data-dashboard-view]) dash-tabs[data-tabs-overflow] {
  display: grid;
  align-items: center;
  border-block-end: 1px solid var(--dashboard-tab-divider);
  column-gap: 4px;
  grid-template-columns: auto minmax(0, 1fr) auto;
}

:where([data-dashboard-view] dash-tabs[data-tabs-overflow]) > .nav-underline {
  border-block-end: 0;
}

:where([data-dashboard-view] dash-tabs) > .dashboard-tabs-scroll:not([hidden]) {
  display: grid;
  padding: 0;
  border: 0;
  border-radius: 8px;
  background: transparent;
  block-size: var(--dashboard-filter-height, 28px);
  color: var(--foreground, CanvasText);
  cursor: var(--cursor-interaction, pointer);
  inline-size: var(--dashboard-filter-height, 28px);
  place-items: center;

  & > svg {
    /* The label sits 4px above the center of the 44px tab hit area. */
    block-size: 16px;
    inline-size: 16px;
    translate: 0 -4px;
  }

  &:is([data-direction="earlier"], :dir(rtl)) > svg {
    scale: -1 1;
  }

  &[data-direction="earlier"]:dir(rtl) > svg {
    scale: 1;
  }

  &[aria-disabled="true"] {
    color: var(--muted-foreground, GrayText);
    cursor: default;
  }

  &:not([aria-disabled="true"]):hover {
    background: var(--muted, ButtonFace);
  }

  &:focus-visible {
    outline: 2px solid var(--ring, Highlight);
    outline-offset: 1px;
  }
}

:where(dash-tabs) > .nav-underline > button {
  flex: none;
  padding: 0 0 10px;
  border: 0;
  border-radius: 0;
  margin: 0;
  appearance: none;
  background: transparent;
  border-block-end: 2px solid transparent;
  color: var(--tab-caption);
  cursor: var(--cursor-interaction, pointer);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  -webkit-tap-highlight-color: transparent;
  text-align: start;
  white-space: nowrap;
}

:where(dash-tabs) > .nav-underline > button:is(:hover, [aria-selected="true"]) {
  color: var(--foreground, CanvasText);
}

:where(dash-tabs) > .nav-underline > button[aria-selected="true"] {
  border-block-end-color: currentcolor;
}

:where([data-dashboard-view] dash-tabs) > .nav-underline > button {
  position: relative;
  padding: 8px 0 16px;
  border-block-end-style: none;
  font-size: 14px;
  font-weight: 400;
  line-height: 20px;
}

:where([data-dashboard-view] dash-tabs)
  > .nav-underline:where([data-tab-tooltips])
  > button {
  max-inline-size: min(180px, 100cqi);
}

@media (any-pointer: coarse) {
  :where([data-dashboard-view] dash-tabs) > .nav-underline > button {
    max-inline-size: none;
  }
}

:where([data-dashboard-view] dash-tabs) > .nav-underline .dashboard-tab-label {
  overflow: hidden;
  display: block;
}

:where([data-dashboard-view] dash-tabs)
  > .nav-underline
  > button[data-label-overflow] {
  & > .dashboard-tab-label {
    mask-image: linear-gradient(to right, black calc(100% - 32px), transparent);
  }

  & > .dashboard-tab-label:where(:dir(rtl)) {
    mask-image: linear-gradient(to left, black calc(100% - 32px), transparent);
  }
}

:where([data-dashboard-view] dash-tabs) > .dashboard-tab-tooltip {
  position: fixed;
  inset: auto;
  overflow: visible;
  padding: 4px 8px;
  border: 1px solid var(--dashboard-tab-divider);
  border-radius: 8px;
  margin: 0;
  background: var(--card, Canvas);
  color: var(--foreground, CanvasText);
  font: inherit;
  font-size: 13px;
  inline-size: max-content;
  line-height: 18px;
  max-inline-size: min(320px, calc(100% - 16px));
  overflow-wrap: anywhere;

  /* Scroll only the text so the hover bridge can extend past the border. */
  & > span {
    display: block;
    max-block-size: max(1lh, calc(var(--label-room) - 10px));
    overflow-y: auto;
  }

  /* Keep the label open while the pointer crosses the gap from the tab. */
  &::before {
    position: absolute;
    block-size: 5px;
    content: "";
    inset-block-end: 100%;
    inset-inline: 0;
  }

  &[data-above]::before {
    inset-block: 100% auto;
  }
}

:where([data-dashboard-view] dash-tabs)
  > .nav-underline
  > button
  > span[aria-hidden] {
  position: absolute;
  bottom: 0;
  height: 1px;
  background: currentcolor;
  inset-inline: 0;
  pointer-events: none;
  transform-origin: left;
}

@media (forced-colors: active) {
  :where([data-dashboard-view] dash-tabs)
    > .nav-underline
    > button
    > span[aria-hidden] {
    background: Highlight;
  }

  :where([data-dashboard-view] dash-tabs)
    > .nav-underline
    > button[data-label-overflow]
    > .dashboard-tab-label {
    mask-image: none;
    text-overflow: ellipsis;
  }
}

:where(dash-tabs) > .nav-underline > button:focus-visible {
  outline: 2px solid var(--ring, Highlight);
  outline-offset: -2px;
}

@media (width <= 600px) {
  :where(dash-tabs) > .nav-underline {
    gap: 18px;
  }
}
`;function ne(r){if(customElements.get("dash-tabs"))return;class o extends HTMLElement{static observedAttributes=["value","aria-label","variant"];#d=[];#e=this.ownerDocument.createElement("div");#s=this.ownerDocument.createElement("style");#i=this.ownerDocument.createElement("span");#t=this.ownerDocument.createElement("span");#n=this.ownerDocument.createElement("span");#h;#r;#u;#v="keyboard";#a=matchMedia("(any-pointer: fine)");#o=this.#f("earlier","Scroll to earlier tabs");#l=this.#f("later","Scroll to later tabs");#p=new ResizeObserver(()=>this.#m());#b;#c=0;#E=Promise.resolve();constructor(){super(),this.#i.setAttribute("aria-hidden","true"),this.#t.className="dashboard-tab-tooltip",this.#n.tabIndex=-1,this.#t.append(this.#n),typeof this.#t.showPopover=="function"&&(this.#t.popover="manual",this.#e.setAttribute("data-tab-tooltips","")),this.#t.setAttribute("aria-hidden","true"),this.#s.textContent=te,this.#e.setAttribute("role","tablist");for(let e of["items","value","variant"]){if(!Object.hasOwn(this,e))continue;let n=Reflect.get(this,e);Reflect.deleteProperty(this,e),Reflect.set(this,e,n)}}get ready(){return this.#E}get items(){return this.#d}set items(e){if(!Array.isArray(e))throw new TypeError("Tab items must be an array.");let n=new Set,i=e.map(l=>{if(!l||typeof l.value!="string"||!l.value.trim()||typeof l.label!="string"||!l.label.trim())throw new TypeError("Each tab needs a value and a label.");if(n.has(l.value))throw new TypeError("Tab values must be unique.");return n.add(l.value),{value:l.value,label:l.label}}),s=this.ownerDocument.activeElement,a=s&&this.#e.contains(s)?s.getAttribute("value"):null;if(this.#d=i,this.#e.replaceChildren(...i.map(({value:l,label:d})=>{let c=this.ownerDocument.createElement("button");c.type="button",c.setAttribute("role","tab"),c.value=l;let h=this.ownerDocument.createElement("span");return h.className="dashboard-tab-label",h.dir="auto",h.textContent=d,c.append(h),c})),this.#M(),this.#x(),a!=null){let l=this.#e.querySelectorAll("button");(Array.from(l).find(d=>d.value===a)??this.#e.querySelector('[aria-selected="true"]'))?.focus()}}get value(){let e=this.getAttribute("value");return this.#d.find(n=>n.value===e)?.value??this.#d[0]?.value??""}set value(e){this.setAttribute("value",e)}get variant(){return this.getAttribute("variant")==="underline"?"underline":"pills"}set variant(e){this.setAttribute("variant",e)}connectedCallback(){r?.(this,!0),this.#e.parentElement!==this&&this.append(this.#s,this.#e),this.#M(),this.#e.addEventListener("click",this.#P),this.#e.addEventListener("keydown",this.#O),this.#e.addEventListener("focusin",this.#L),this.#e.addEventListener("focusout",this.#H),this.#e.addEventListener("pointerover",this.#B),this.#e.addEventListener("pointerout",this.#C),this.#t.addEventListener("pointerout",this.#C),this.#e.addEventListener("scroll",this.#m,{passive:!0}),this.#a.addEventListener("change",this.#m),this.#o.addEventListener("click",this.#A),this.#l.addEventListener("click",this.#A),this.#x(),this.#E=Promise.resolve().then(()=>{this.isConnected&&(r?.(this,!1),this.dispatchEvent(new Event("viz-ready")))})}disconnectedCallback(){this.#e.removeEventListener("click",this.#P),this.#e.removeEventListener("keydown",this.#O),this.#e.removeEventListener("focusin",this.#L),this.#e.removeEventListener("focusout",this.#H),this.#e.removeEventListener("pointerover",this.#B),this.#e.removeEventListener("pointerout",this.#C),this.#t.removeEventListener("pointerout",this.#C),this.#u=void 0,this.#r=void 0,this.#w(),this.#e.removeEventListener("scroll",this.#m),this.#a.removeEventListener("change",this.#m),this.#o.removeEventListener("click",this.#A),this.#l.removeEventListener("click",this.#A),this.#p.disconnect(),this.#T(),cancelAnimationFrame(this.#c),this.#c=0,r?.(this,!1)}attributeChangedCallback(e){this.#M(),e==="variant"&&this.#x()}#f(e,n){let i=this.ownerDocument.createElement("button");return i.type="button",i.className="dashboard-tabs-scroll",i.dataset.direction=e,i.setAttribute("aria-label",n),i.hidden=!0,i.innerHTML=`<svg aria-hidden="true" viewBox="0 0 24 24" fill="currentColor">
        <path d="M9.29289 18.7071C8.90237 18.3166 8.90237 17.6834 9.29289 17.2929L14.5858 12L9.29289 6.70711C8.90237 6.31658 8.90237 5.68342 9.29289 5.29289C9.68342 4.90237 10.3166 4.90237 10.7071 5.29289L16.7071 11.2929C16.8946 11.4804 17 11.7348 17 12C17 12.2652 16.8946 12.5196 16.7071 12.7071L10.7071 18.7071C10.3166 19.0976 9.68342 19.0976 9.29289 18.7071Z"/>
      </svg>`,i}#x(){if(this.#p.disconnect(),!!this.isConnected&&(this.#m(),this.variant==="underline")){this.#p.observe(this),this.#p.observe(this.#e);for(let e of this.#e.children)this.#p.observe(e)}}#m=()=>{this.#c||(this.#c=requestAnimationFrame(()=>{this.#c=0,this.#g()}))};#y(){return this.variant==="underline"&&this.closest("[data-dashboard-view]")!=null}#g(){let e=this.#y(),n=e&&this.#a.matches&&this.#e.scrollWidth>this.clientWidth+1;if(n!==this.hasAttribute("data-tabs-overflow")){let a=this.ownerDocument.activeElement;!n&&(a===this.#o||a===this.#l)&&this.#e.querySelector('[aria-selected="true"]')?.focus({preventScroll:!0}),n&&this.#o.parentElement!==this&&(this.#e.before(this.#o),this.#e.after(this.#l)),this.#o.hidden=this.#l.hidden=!n,this.toggleAttribute("data-tabs-overflow",n)}for(let a of this.#e.querySelectorAll("button")){let l=a.querySelector(".dashboard-tab-label");a.toggleAttribute("data-label-overflow",e&&l!=null&&l.scrollWidth>l.clientWidth)}if(e&&!this.#i.isConnected){let a=this.#e.querySelector('[aria-selected="true"]');a&&this.#S(a)}else e||this.#i.remove();if(this.#k(),!n){this.#T();return}if(!this.#b){this.#b=new MutationObserver(this.#R);for(let a=this.#e;a;a=a.parentElement)this.#b.observe(a,{attributeFilter:["dir","class","style"]})}this.#R();let i=Math.abs(this.#e.scrollLeft),s=this.#e.scrollWidth-this.#e.clientWidth;this.#o.setAttribute("aria-disabled",String(i<=1)),this.#l.setAttribute("aria-disabled",String(s-i<=1))}#T(){this.#b?.disconnect(),this.#b=void 0}#R=()=>{let e=getComputedStyle(this.#e).direction;this.#o.dir!==e&&(this.#o.dir=this.#l.dir=e)};#L=()=>{this.#v="keyboard",this.#k()};#H=()=>{queueMicrotask(this.#k)};#B=e=>{if(e.pointerType==="touch"||!(e.target instanceof Element))return;let n=e.target.closest("button");!n||n===this.#u||(this.#u=n,this.#v="pointer",this.#k())};#C=e=>{e.relatedTarget instanceof Node&&(this.#u?.contains(e.relatedTarget)||this.#t.contains(e.relatedTarget))||(this.#u=void 0,this.#k())};#k=()=>{if(!this.isConnected||!this.#e.hasAttribute("data-tab-tooltips"))return;let e=l=>{if(!l?.isConnected)return;if(l.hasAttribute("data-label-overflow"))return l;if(!this.#y())return;let d=this.#e.getBoundingClientRect(),c=l.getBoundingClientRect();if(c.left<d.left-.5||c.right>d.right+.5)return l},n=e(this.#e.querySelector("button:focus-visible")),i=e(this.#u);this.#r!==n&&this.#r!==i&&(this.#r=void 0);let s=this.#v==="pointer"?i??n:n??i;if(!s||s===this.#r){this.#w();return}s!==this.#h&&(this.#n.scrollTop=0),this.#n.textContent=s.textContent,this.#h=s;let a=this.#t;a.isConnected||this.append(a),a.matches(":popover-open")||(a.showPopover(),this.ownerDocument.addEventListener("scroll",this.#D,!0),this.ownerDocument.addEventListener("keydown",this.#z),this.ownerDocument.defaultView?.addEventListener("resize",this.#D)),this.#D()};#z=e=>{e.key!=="Escape"||e.defaultPrevented||(e.preventDefault(),this.#r=this.#h,this.#w())};#D=()=>{let e=this.#h;if(!e||!this.#e.contains(e)){this.#w();return}let n=this.#t,i=this.ownerDocument.documentElement,s=e.getBoundingClientRect(),a=this.#e.getBoundingClientRect(),l=Math.max(s.left,a.left),d=Math.min(s.right,a.right);if(l>=d||s.bottom<0||s.top>=i.clientHeight){this.#w();return}let c=s.bottom+4,h=i.clientHeight-c,u=s.top-4,m=Math.floor(Math.max(u,h))-8;n.style.setProperty("--label-room",`${m}px`);let L=e.matches(":dir(rtl)")?d-n.offsetWidth:l,y=u-n.offsetHeight,w=n.offsetHeight<=h-8;n.toggleAttribute("data-above",!w),n.style.left=`${Math.max(8,Math.min(L,i.clientWidth-n.offsetWidth-8))}px`,n.style.top=`${w?c:Math.max(8,y)}px`};#w=()=>{this.#h=void 0,this.ownerDocument.removeEventListener("keydown",this.#z),this.ownerDocument.defaultView?.removeEventListener("resize",this.#D),this.#t.isConnected&&this.#t.hidePopover?.(),this.ownerDocument.removeEventListener("scroll",this.#D,!0)};#A=e=>{if(e.defaultPrevented)return;let n=e.currentTarget===this.#o?this.#o:this.#l;if(n.getAttribute("aria-disabled")==="true")return;let i=getComputedStyle(this.#e).direction==="rtl",s=n===this.#l;this.#e.scrollBy({left:(s!==i?1:-1)*this.#e.clientWidth,behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"})};#M(){let e=this.variant==="pills";this.#e.className=e?"nav nav-pills":"nav nav-underline",this.#e.setAttribute("aria-label",this.getAttribute("aria-label")||"Views");let n=this.#y();n||this.#i.remove();let i=this.value;for(let s of this.#e.querySelectorAll("button")){let a=s.value===i;s.classList.toggle("nav-link",e),s.classList.toggle("active",a),s.setAttribute("aria-selected",String(a)),s.tabIndex=a?0:-1,a&&n&&this.#S(s)}}#S(e){let n=this.#i;if(n.parentElement===e)return;let i=n.isConnected?n.getBoundingClientRect():null;for(let d of n.getAnimations())d.cancel();if(e.append(n),!i?.width||matchMedia("(prefers-reduced-motion: reduce)").matches)return;let s=n.getBoundingClientRect();if(!s.width)return;let a=this.#e.getBoundingClientRect();if(i.right<=a.left||i.left>=a.right)return;let l=100*(i.left-s.left)/s.width;n.animate([{transform:`translateX(${l}%) scaleX(${i.width/s.width})`},{transform:"none"}],{duration:180,easing:"cubic-bezier(.22, 1, .36, 1)"})}#I(e){this.value!==e&&(this.value=e,this.dispatchEvent(new CustomEvent("change",{bubbles:!0,composed:!0,detail:{value:e}})))}#P=e=>{if(e.defaultPrevented)return;let n=Array.from(this.#e.querySelectorAll("button")).find(i=>e.target instanceof Node&&i.contains(e.target));n&&this.#I(n.value)};#O=e=>{if(e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey)return;let n=Array.from(this.#e.querySelectorAll("button")),i=n.findIndex(a=>a===e.target);if(i<0)return;let s;switch(e.key){case"PageUp":case"PageDown":{if(this.#h!==e.target)return;let a=this.#n,l=a.scrollTop;a.scrollTop+=(e.key==="PageUp"?-1:1)*a.clientHeight,a.scrollTop!==l&&e.preventDefault();return}case"Home":s=0;break;case"End":s=n.length-1;break;case"ArrowLeft":case"ArrowRight":{let a=this.#y()&&getComputedStyle(this.#e).direction==="rtl",l=e.key==="ArrowRight"!==a;s=(i+(l?1:-1)+n.length)%n.length;break}case"ArrowUp":s=(i+n.length-1)%n.length;break;case"ArrowDown":s=(i+1)%n.length;break;default:return}e.preventDefault(),n[s].focus(),this.#I(n[s].value)}}customElements.define("dash-tabs",o)}ne();
