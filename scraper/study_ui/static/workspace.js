"use strict";

const byId = (id) => document.getElementById(id);
const graphs = { ask: null, editor: null };
let mode;
let editorResult;
let selectedId;

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function sourceLink(passage) {
  if (!passage.url) return element("span", passage.title);
  const link = element("a", passage.title + " ↗");
  link.href = passage.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

async function send(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "The workspace could not complete the request.");
  }
  return response;
}

async function request(path, body) {
  return (await send(path, body)).json();
}

async function* searchUpdates(body) {
  const response = await send("/api/search/stream", body);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (line) yield JSON.parse(line);
      }
      if (done) {
        if (buffer.trim()) yield JSON.parse(buffer);
        return;
      }
    }
  } finally {
    reader.releaseLock();
  }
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
      "text-wrap": "ellipsis", "text-max-width": "104px",
      "text-valign": "center", "text-halign": "center", color: "#233a31",
      "background-color": "#e9f0e9", "border-color": "#aabdb0", "border-width": 1.5,
    },
  },
  { selector: 'node[kind = "scripture"]', style: { "background-color": "#286347", "border-color": "#215339", color: "#fff" } },
  { selector: 'node[kind = "talk"]', style: { "background-color": "#f8edcf", "border-color": "#d8b77a" } },
  { selector: 'node[kind = "book"]', style: { "background-color": "#eee2f4", "border-color": "#bf9ccc" } },
  { selector: 'node[kind = "topic"], node[kind = "entity"]', style: { "background-color": "#e6ecf6", "border-color": "#a6b7cf", width: 96, "text-max-width": "86px" } },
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
      ...data.nodes.map((node) => mode === "sample"
        ? { data: node, position: { x: node.x, y: node.y } } : { data: node }),
      ...data.edges.map((edge) => ({ data: edge })),
    ],
    style: graphStyles,
    layout: mode === "sample" ? { name: "preset", fit: false }
      : { name: "cose", animate: false, fit: false, nodeDimensionsIncludeLabels: true },
    selectionType: "single",
    minZoom: .12,
    maxZoom: 2.5,
    boxSelectionEnabled: false,
  });
  graph.on("tap", "node, edge", (event) => onSelect(event.target.id()));
  graphs[which] = graph;
  fitGraph(which);
}

function renderExplanation(paragraphs, numbers, notice = "", metadata = "") {
  const explanation = byId("explanation");
  explanation.replaceChildren();
  byId("explanation-card").hidden = !notice && !paragraphs.length;
  byId("explanation-meta").textContent = metadata;
  if (notice) explanation.append(element("p", notice, "explanation-notice"));
  for (const item of paragraphs) {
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
}

function renderResult(result) {
  if (mode === "live") {
    editorResult = result;
    selectedId = null;
    byId("graph-selection").replaceChildren();
    graphs.editor?.destroy();
    graphs.editor = null;
  }
  const passages = byId("passages");
  passages.replaceChildren();
  const numbers = new Map(result.passages.map((passage, index) => [passage.id, index + 1]));
  const resultTotal = result.passages.length;
  const count = resultTotal ? `${resultTotal} passage${resultTotal === 1 ? "" : "s"}` : "";
  byId("live-result-count").textContent = mode === "live" ? count : "";
  byId("search-status").textContent = `Found ${resultTotal} supporting passages.`;
  byId("graph-count").textContent = `${result.graph.nodes.length} nodes · ${result.graph.edges.length} relationships`;
  const empty = byId("passages-empty");
  empty.hidden = resultTotal > 0;
  empty.textContent = "No matching passages in the selected sources.";
  showGraphEmpty("ask", result);
  renderExplanation(result.explanation, numbers, mode === "live" && resultTotal ? "Generating commentary…" : "",
    mode === "sample" ? count : "");
  for (const passage of result.passages) {
    const card = element("article", "", "passage");
    card.id = "passage-" + passage.id;
    const top = element("div", "", "passage-top");
    const heading = element("h3");
    heading.append(element("span", String(numbers.get(passage.id)).padStart(2, "0"), "citation-number"), sourceLink(passage));
    const origin = passage.origin === "graph" ? element("span", "Graph connection", "origin graph-origin")
      : element("span", "Search match", "origin");
    top.append(heading, origin);
    card.append(top);
    if (passage.detail) card.append(element("p", passage.detail, "passage-meta"));
    const excerpt = mode === "live" && passage.quote.length > 460
      ? passage.quote.slice(0, 460).replace(/\s+\S*$/, "") : passage.quote;
    const quote = element("blockquote", excerpt);
    if (excerpt.length < passage.quote.length) {
      const full = element("details", "", "full-passage");
      full.append(element("summary", "Continue reading"), element("p", passage.quote.slice(excerpt.length).trimStart()));
      quote.append(full);
    }
    card.append(quote);
    passages.append(card);
  }
  renderGraph("ask", result.graph);
  showView();
  return numbers;
}

function itemsInEditor() {
  return editorResult ? [...editorResult.graph.nodes, ...editorResult.graph.edges] : [];
}

function labelFor(item) {
  const node = (id) => editorResult.graph.nodes.find((entry) => entry.id === id);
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
  const inspector = byId("inspector-detail");
  byId("inspector-selection").hidden = !item;
  byId("preview-button").hidden = !item || mode !== "sample";
  if (!item) {
    inspector.replaceChildren(element("p", "Select a node or relationship from a search graph."));
    return;
  }
  selectedId = item.id;
  selection.value = item.id;
  const evidence = item.kind
    ? [...new Set(editorResult.graph.edges.filter((edge) => edge.source === item.id || edge.target === item.id)
      .flatMap((edge) => edge.evidence))]
    : item.evidence;
  inspector.replaceChildren(element("h3", labelFor(item)));
  inspector.append(element("p", item.kind
    ? `${item.type || item.kind} · ${evidence.length} related passage${evidence.length === 1 ? "" : "s"}`
    : `${item.label} · ${evidence.length} supporting passage${evidence.length === 1 ? "" : "s"}`));
  for (const sourceId of evidence) {
    const passage = editorResult.passages.find((row) => row.id === sourceId);
    if (!passage) continue;
    const source = mode === "live" ? element("a", passage.title) : sourceLink(passage);
    if (mode === "live") source.href = "#passage-" + sourceId;
    inspector.append(source);
  }
  graphs.editor?.elements().unselect();
  graphs.editor?.getElementById(item.id).select();
  showError("preview-error");
}

function showGraphEmpty(which, result) {
  const empty = byId(which + "-graph-empty");
  empty.hidden = Boolean(result?.graph.nodes.length);
  if (result) empty.textContent = result.graph_notice || (result.graph_expanded === false
    ? "Graph traversal is off for this search." : "No graph connections for this search.");
}

function showView() {
  const isGraph = location.hash === "#graph";
  byId("ask-view").hidden = isGraph;
  byId("graph-view").hidden = !isGraph;
  byId("source-section").hidden = isGraph;
  byId("current-view").textContent = isGraph ? byId("graph-nav-label").textContent : "Ask";
  for (const link of document.querySelectorAll(".nav-link")) {
    if (link.dataset.view === (isGraph ? "graph" : "ask")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (isGraph) {
    if (editorResult && !graphs.editor) renderGraph("editor", editorResult.graph);
    else fitGraph("editor");
    if (!graphs.editor && !editorResult) byId("editor-graph").replaceChildren();
    const graph = editorResult?.graph;
    byId("editor-graph-count").textContent = graph?.nodes.length
      ? `${graph.nodes.length} nodes · ${graph.edges.length} relationships` : "";
    showGraphEmpty("editor", editorResult);
    renderInspector();
  } else {
    fitGraph("ask");
    if (location.hash.startsWith("#passage-")) byId(location.hash.slice(1))?.scrollIntoView();
  }
}

async function submitSearch(event) {
  event.preventDefault();
  showError("search-error");
  const collections = [...document.querySelectorAll("#source-filters input:checked")].map((input) => input.value);
  if (!collections.length) {
    showError("search-error", "Select at least one source to search.");
    return;
  }
  const button = byId("ask-button");
  button.disabled = true;
  byId("ask-label").textContent = "Searching…";
  byId("search-status").textContent = "Searching passages.";
  let numbers;
  let waitingForCommentary = false;
  try {
    for await (const update of searchUpdates({
      question: byId("question").value,
      collections,
      expand: byId("expand-graph").checked,
    })) {
      if (update.type === "retrieval") {
        numbers = renderResult(update.result);
        waitingForCommentary = mode === "live" && numbers.size > 0;
        if (waitingForCommentary) byId("ask-label").textContent = "Writing commentary…";
      } else if (update.type === "commentary" && numbers) {
        renderExplanation(update.explanation, numbers, update.notice, update.model);
        waitingForCommentary = false;
        byId("search-status").textContent = update.notice || "Cited commentary ready.";
      }
    }
    if (waitingForCommentary || !numbers) throw new Error("The search connection was interrupted.");
  } catch (error) {
    if (waitingForCommentary) {
      const notice = "The commentary connection was interrupted. The retrieved passages are ready to read.";
      renderExplanation([], numbers, notice);
      byId("search-status").textContent = notice;
    } else {
      showError("search-error", error.message);
      byId("search-status").textContent = "";
    }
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
    mode = workspace.mode;
    const isSample = mode === "sample";
    byId("explanation-title").textContent = isSample ? "Explanation" : "Commentary";
    byId("workspace-mode").textContent = isSample ? "Sample data" : "Live search";
    byId("workspace-mode").dataset.mode = mode;
    byId("workspace-mode").hidden = false;
    byId("graph-nav-label").textContent = isSample ? "Graph editor" : "Graph";
    byId("graph-heading").textContent = isSample ? "Graph editor" : "Search graph";
    byId("editor-graph-heading").textContent = isSample ? "Sample graph" : "Connections";
    for (const label of document.querySelectorAll(".entity-label")) label.textContent = isSample ? "Topic" : "Entity";
    for (const label of document.querySelectorAll(".book-legend")) label.hidden = isSample;
    for (const [id, name] of Object.entries(workspace.collections)) {
      const label = element("label", "", "source-option");
      const input = element("input");
      input.type = "checkbox";
      input.value = id;
      input.checked = true;
      label.append(input, document.createTextNode(name));
      byId("source-filters").append(label);
    }
    if (isSample) {
      editorResult = workspace.example;
      selectedId = "nephi";
      byId("question").value = editorResult.question;
      renderResult(editorResult);
    } else {
      showView();
    }
  } catch (error) {
    showError("workspace-error", error.message);
  }
}

start();
