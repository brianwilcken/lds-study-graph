"use strict";

const byId = (id) => document.getElementById(id);
const graphs = { ask: null, editor: null };
let sample;
let selectedId = "nephi";

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text) item.textContent = text;
  if (className) item.className = className;
  return item;
}

async function request(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "The workspace could not complete the request.");
  }
  return response.json();
}

function showError(id, message = "") {
  const notice = byId(id);
  notice.textContent = message;
  notice.hidden = !message;
}

function fitGraph(which) {
  const graph = graphs[which];
  if (!graph || !graph.nodes().length) return;
  graph.resize();
  graph.fit(graph.elements(), 25);
}

const graphStyles = [
  {
    selector: "node",
    style: {
      shape: "round-rectangle", width: 114, height: 38, label: "data(label)",
      "font-size": 12, "font-weight": 600, "font-family": "system-ui, sans-serif",
      "text-valign": "center", "text-halign": "center", color: "#233a31",
      "background-color": "#e9f0e9", "border-color": "#aabdb0", "border-width": 1.5,
    },
  },
  { selector: 'node[kind = "scripture"]', style: { "background-color": "#286347", "border-color": "#215339", color: "#fff" } },
  { selector: 'node[kind = "talk"]', style: { "background-color": "#f8edcf", "border-color": "#d8b77a" } },
  { selector: 'node[kind = "topic"]', style: { "background-color": "#e6ecf6", "border-color": "#a6b7cf", width: 96 } },
  {
    selector: "edge",
    style: {
      width: 1.5, "curve-style": "bezier", "line-color": "#7d9384", "target-arrow-shape": "triangle",
      "target-arrow-color": "#7d9384", "arrow-scale": .65, label: "data(label)", "font-size": 10,
      color: "#46584d", "text-background-color": "#f8faf6", "text-background-opacity": 1,
      "text-background-padding": 3, "text-margin-y": -5,
    },
  },
  { selector: "node:selected", style: { "border-color": "#286347", "border-width": 3 } },
  { selector: "node:selected[kind = 'scripture']", style: { "border-color": "#80ab7f", "border-width": 3 } },
  { selector: "edge:selected", style: { "line-color": "#286347", "target-arrow-color": "#286347", width: 3 } },
];

function renderGraph(which, data) {
  const canvas = byId(which + "-graph");
  if (graphs[which]) graphs[which].destroy();
  graphs[which] = null;
  canvas.replaceChildren();
  if (!data.nodes.length) return;
  const onSelect = (id) => {
    selectedId = id;
    if (which === "ask") window.location.hash = "graph";
    else renderInspector();
  };
  if (!window.cytoscape) {
    const list = element("div", "", "graph-fallback");
    for (const node of data.nodes) {
      const button = element("button", node.label, "button quiet");
      button.type = "button";
      button.addEventListener("click", () => onSelect(node.id));
      list.append(button);
    }
    canvas.append(list);
    return;
  }
  const graph = window.cytoscape({
    container: canvas,
    elements: [
      ...data.nodes.map((node) => ({ data: node, position: { x: node.x, y: node.y } })),
      ...data.edges.map((edge) => ({ data: edge })),
    ],
    style: graphStyles,
    layout: { name: "preset", fit: false },
    selectionType: "single",
    minZoom: .3,
    maxZoom: 2.5,
    boxSelectionEnabled: false,
  });
  graph.on("tap", "node, edge", (event) => onSelect(event.target.id()));
  graphs[which] = graph;
  fitGraph(which);
}

function renderResult(result) {
  const passages = byId("passages");
  const explanation = byId("explanation");
  passages.replaceChildren();
  explanation.replaceChildren();
  const numbers = new Map(result.passages.map((passage, index) => [passage.id, index + 1]));
  const resultTotal = result.passages.length;
  byId("result-count").textContent = resultTotal ? `${resultTotal} supporting passage${resultTotal === 1 ? "" : "s"}` : "";
  byId("search-status").textContent = `Found ${resultTotal} supporting passages.`;
  byId("graph-count").textContent = `${result.graph.nodes.length} nodes · ${result.graph.edges.length} relationships`;
  byId("ask-graph-empty").hidden = result.graph.nodes.length > 0;
  if (!result.explanation.length) {
    explanation.append(element("p", "No matching passages in the selected sample sources. Try 1 Nephi 3:7 or faith."));
  }
  for (const item of result.explanation) {
    const paragraph = element("p", item.text);
    for (const sourceId of item.citations) {
      if (!numbers.has(sourceId)) continue;
      const number = numbers.get(sourceId);
      const citation = element("a", String(number), "citation");
      citation.href = "#passage-" + sourceId;
      citation.setAttribute("aria-label", `Go to supporting passage ${number}`);
      paragraph.append(citation);
    }
    explanation.append(paragraph);
  }
  for (const passage of result.passages) {
    const card = element("article", "", "passage");
    card.id = "passage-" + passage.id;
    const top = element("div", "", "passage-top");
    const heading = element("h3");
    const source = element("a", passage.title + " ↗");
    source.href = passage.url;
    source.target = "_blank";
    source.rel = "noopener noreferrer";
    heading.append(element("span", String(numbers.get(passage.id)).padStart(2, "0"), "citation-number"), source);
    const origin = passage.origin === "graph" ? element("span", "Graph connection", "origin graph-origin")
      : element("span", "Search match", "origin");
    top.append(heading, origin);
    card.append(top, element("p", passage.detail, "passage-meta"), element("blockquote", `“${passage.quote}”`));
    passages.append(card);
  }
  renderGraph("ask", result.graph);
}

function itemsInEditor() {
  return [...sample.graph.nodes, ...sample.graph.edges];
}

function labelFor(item) {
  const node = (id) => sample.graph.nodes.find((entry) => entry.id === id);
  return item.kind ? item.label : `${node(item.source).label} → ${node(item.target).label}`;
}

function renderInspector() {
  const selection = byId("graph-selection");
  if (!selection.options.length) {
    for (const item of itemsInEditor()) {
      const option = element("option", labelFor(item));
      option.value = item.id;
      selection.append(option);
    }
  }
  const item = itemsInEditor().find((entry) => entry.id === selectedId) || itemsInEditor()[0];
  if (!item) return;
  selectedId = item.id;
  selection.value = item.id;
  const inspector = byId("inspector-detail");
  const evidence = item.kind
    ? [...new Set(sample.graph.edges.filter((edge) => edge.source === item.id || edge.target === item.id)
      .flatMap((edge) => edge.evidence))]
    : item.evidence;
  inspector.replaceChildren(element("h3", labelFor(item)));
  inspector.append(element("p", item.kind
    ? `${item.kind[0].toUpperCase() + item.kind.slice(1)} node · ${evidence.length} related passages`
    : `${item.label} · ${evidence.length} supporting passage${evidence.length === 1 ? "" : "s"}`));
  for (const sourceId of evidence) {
    const passage = sample.passages.find((row) => row.id === sourceId);
    if (!passage) continue;
    const source = element("a", passage.title + " ↗");
    source.href = passage.url;
    source.target = "_blank";
    source.rel = "noopener noreferrer";
    inspector.append(source);
  }
  graphs.editor?.elements().unselect();
  graphs.editor?.getElementById(item.id).select();
  showError("preview-error");
}

function showView() {
  const isGraph = location.hash === "#graph";
  byId("ask-view").hidden = isGraph;
  byId("graph-view").hidden = !isGraph;
  byId("source-section").hidden = isGraph;
  byId("current-view").textContent = isGraph ? "Graph editor" : "Ask";
  for (const link of document.querySelectorAll(".nav-link")) {
    if (link.dataset.view === (isGraph ? "graph" : "ask")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (isGraph && sample) {
    if (!graphs.editor) renderGraph("editor", sample.graph);
    else fitGraph("editor");
    renderInspector();
  } else {
    fitGraph("ask");
  }
}

async function submitSearch(event) {
  event.preventDefault();
  showError("search-error");
  const button = byId("ask-button");
  button.disabled = true;
  byId("ask-label").textContent = "Searching…";
  byId("search-status").textContent = "Searching the sample sources.";
  try {
    const result = await request("/api/search", {
      question: byId("question").value,
      collections: [...document.querySelectorAll("#source-filters input:checked")].map((input) => input.value),
      expand: byId("expand-graph").checked,
    });
    renderResult(result);
  } catch (error) {
    showError("search-error", error.message);
    byId("search-status").textContent = "";
  } finally {
    byId("ask-label").textContent = "Ask";
    button.disabled = false;
  }
}

async function previewRemoval() {
  const item = itemsInEditor().find((entry) => entry.id === selectedId);
  if (!item) return;
  const button = byId("preview-button");
  button.disabled = true;
  showError("preview-error");
  try {
    const preview = await request("/api/graph/preview", { id: item.id, kind: item.kind ? "node" : "edge" });
    const details = byId("preview-details");
    details.replaceChildren();
    for (const [label, values] of [["Nodes", preview.nodes], ["Relationships", preview.edges]]) {
      details.append(element("p", `${label} (${values.length})`));
      if (!values.length) continue;
      const list = element("ul");
      for (const value of values) list.append(element("li", value));
      details.append(list);
    }
    details.append(element("p", `Evidence links (${preview.evidence_links})`));
    byId("preview-dialog").showModal();
  } catch (error) {
    showError("preview-error", error.message);
  } finally {
    button.disabled = false;
  }
}

async function start() {
  byId("ask-form").addEventListener("submit", submitSearch);
  byId("preview-button").addEventListener("click", previewRemoval);
  byId("graph-selection").addEventListener("change", (event) => {
    selectedId = event.target.value;
    renderInspector();
  });
  for (const button of document.querySelectorAll("[data-fit]")) {
    button.addEventListener("click", () => fitGraph(button.dataset.fit));
  }
  window.addEventListener("resize", () => fitGraph(location.hash === "#graph" ? "editor" : "ask"));
  window.addEventListener("hashchange", showView);
  try {
    const workspace = await request("/api/workspace");
    sample = workspace.example;
    byId("question").value = sample.question;
    byId("editor-graph-count").textContent = `${sample.graph.nodes.length} nodes · ${sample.graph.edges.length} relationships`;
    for (const [id, name] of Object.entries(workspace.collections)) {
      const label = element("label", "", "source-option");
      const input = element("input");
      input.type = "checkbox";
      input.value = id;
      input.checked = true;
      label.append(input, document.createTextNode(name));
      byId("source-filters").append(label);
    }
    renderResult(sample);
    showView();
  } catch (error) {
    showError("workspace-error", error.message);
  }
}

start();
