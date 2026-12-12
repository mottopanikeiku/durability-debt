"use strict";

const data = JSON.parse(document.getElementById("scenario-data").textContent);
const explorer = document.getElementById("interactive");
const timeline = document.getElementById("timeline");
const slider = document.getElementById("boundary");
const previous = document.getElementById("previous");
const next = document.getElementById("next");
const schedules = document.getElementById("schedules");
const tableLink = document.getElementById("table-link");
const initial = data.scenarios.find((trace) => trace.id === data.default_scenario);
const panel = explorer.querySelector(".state-panel");
let scenario, boundary, cells;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function renderTimeline() {
  timeline.replaceChildren(...scenario.checkpoints.map(({ boundary: step }) => {
    const item = element("li");
    const button = element("button", cells[step].dataset.event);
    button.type = "button";
    button.addEventListener("click", () => {
      selectStep(scenario, step);
      if (window.matchMedia("(max-width: 860px)").matches) inspectStep();
    });
    if (scenario.failure_boundaries.includes(step)) {
      button.append(element("span", "Risk", "risk"));
    }
    item.append(button);
    return item;
  }));
}

function render(trace, step) {
  if (cells) {
    cells[boundary].removeAttribute("aria-current");
    cells[boundary].tabIndex = -1;
    timeline.children[boundary].firstChild.removeAttribute("aria-current");
  }
  if (trace !== scenario) {
    scenario = trace;
    cells = schedules.querySelectorAll(`[data-schedule="${scenario.id}"] a`);
    renderTimeline();
    slider.max = scenario.checkpoints.length - 1;
    document.getElementById("selected-trace").textContent = `Source flush: ${scenario.title}`;
  }
  boundary = step;
  const point = scenario.checkpoints[boundary];
  const cell = cells[boundary];
  cell.tabIndex = 0;
  cell.setAttribute("aria-current", "step");
  timeline.children[boundary].firstChild.setAttribute("aria-current", "step");
  tableLink.href = `#table-${scenario.id}-${boundary}`;
  slider.value = boundary;
  slider.setAttribute("aria-valuetext", `Step ${boundary}: ${cell.dataset.event}`);
  const focused = document.activeElement;
  previous.disabled = boundary === 0;
  next.disabled = boundary === scenario.checkpoints.length - 1;
  if ((focused === previous || focused === next) && focused.disabled) slider.focus();
  document.getElementById("step-counter").textContent = `${boundary} / ${slider.max}`;

  const state = document.getElementById("state");
  const cards = element("div", undefined, "record-cards");
  for (const record of ["source", "manifest"]) {
    const card = element("div", undefined, "record-card");
    card.append(element("h4", record), element("p", `Visible: ${point.visible[record]}`),
      element("p", `Forced: ${point.forced[record]}`, "muted"));
    cards.append(card);
  }
  const seen = point.registers[1].seen;
  state.replaceChildren(element("h3", cell.dataset.event), cards,
    element("p", `In memory only: ready ${point.signals.includes("ready") ? "set" : "unset"} · seen ${seen ?? "not read"}`, "muted"));

  document.getElementById("images").replaceChildren(...point.crash_images.map((image) => {
    const row = element("tr", undefined, image.violations.length ? "bad" : "good");
    const outcome = image.violations.length ? `Fails: ${image.disk.manifest} > ${image.disk.source}` : "Recovers";
    row.append(element("td", image.disk.source), element("td", image.disk.manifest), element("td", outcome));
    return row;
  }));
  const unsafe = scenario.failure_boundaries.includes(boundary);
  document.getElementById("crash-count").textContent = `${point.crash_images.length} possible`;
  const verdict = document.getElementById("verdict");
  verdict.className = `verdict ${unsafe ? "bad" : "good"}`;
  if (unsafe) {
    verdict.textContent = point.forced.manifest
      ? "The manifest must survive as 1. The source can still roll back to 0."
      : "Neither write is forced. The manifest can reach disk alone, even before its flush.";
  } else {
    verdict.textContent = point.forced.source
      ? "The source must survive as 1. The manifest cannot be newer than that."
      : "The manifest is still 0. It does not depend on a new source yet.";
  }
}

function selectStep(trace, step) {
  history.replaceState(null, "", `#${trace.id}-${step}`);
  render(trace, step);
}

function inspectStep() {
  slider.focus({ preventScroll: true });
  panel.scrollIntoView();
}

function followLink() {
  const hash = location.hash;
  const key = hash.replace(/^#(table-)?/, "");
  const trace = data.scenarios.find((item) => key.startsWith(`${item.id}-`));
  const point = trace?.checkpoints.find((p) => key === `${trace.id}-${p.boundary}`);
  if (!point) {
    if (!scenario || !hash) render(initial, initial.focus_boundary);
    return;
  }
  render(trace, point.boundary);
  if (hash.startsWith("#table-")) {
    document.getElementById(hash.slice(1)).parentElement.open = true;
  } else {
    inspectStep();
  }
}

// The inspector now handles public step links. Prevent the browser from
// scrolling past it to the fallback; #table-… still targets the summary.
for (const step of document.querySelectorAll("#all-boundaries details[id]")) {
  step.removeAttribute("id");
}
for (const link of document.querySelectorAll(".shortcuts a, #schedules a, #table-link")) {
  if (schedules.contains(link)) link.tabIndex = -1;
  link.addEventListener("click", () => {
    if (location.hash === link.hash) followLink();
  });
}
// One Tab stop for the map. Compare schedules without losing the crash step.
schedules.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  let row = data.scenarios.indexOf(scenario);
  let step = boundary;
  switch (event.key) {
    case "ArrowLeft": step--; break;
    case "ArrowRight": step++; break;
    case "ArrowUp": row--; break;
    case "ArrowDown": row++; break;
    case "Home": step = 0; break;
    case "End": step = scenario.checkpoints.length - 1; break;
    default: return;
  }
  event.preventDefault();
  const trace = data.scenarios[row];
  if (!trace?.checkpoints[step]) return;
  selectStep(trace, step);
  cells[boundary].focus();
});
panel.querySelector(".back-to-map").addEventListener("click", () => {
  explorer.scrollIntoView();
  cells[boundary].focus({ preventScroll: true });
  cells[boundary].scrollIntoView({ block: "nearest", inline: "nearest" });
});
previous.addEventListener("click", () => selectStep(scenario, boundary - 1));
next.addEventListener("click", () => selectStep(scenario, boundary + 1));
slider.addEventListener("input", () => selectStep(scenario, Number(slider.value)));
window.addEventListener("hashchange", followLink);
for (const panel of explorer.querySelectorAll("[hidden]")) panel.hidden = false;
followLink();
