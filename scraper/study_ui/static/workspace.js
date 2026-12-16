"use strict";

const byId = (id) => document.getElementById(id);
const demonstration = document.documentElement.hasAttribute("data-demonstration");
const graphs = { ask: null, editor: null, saved: null };
let needsSources = false;
let mode;
let editorResult;
let liveSession;
let activeAsk;
let selectedId;
let explorationId;
let collectionNames = {};
let historyRequest = 0;
let elevated = false;
let accessReviewer = false;
let importsEnabled = false;
let importRefresh;
let savedImports = [];
let uploadingImports = [];
let renamingImport;
let importPipeline;
let changingImportPipeline = false;
const updatingImports = new Map();

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function citationTooltip(control, title) {
  if (title) {
    control.title = title;
    control.setAttribute("aria-description", title);
  }
  return control;
}

function sourceLink(passage) {
  if (!passage.url) return element("span", passage.title);
  const link = element("a", passage.title + " ↗");
  link.href = passage.url;
  // Older uploads store the ingestion server's localhost URL. Use the signed-in site.
  if (passage.collection === "imported" && link.pathname.startsWith("/api/imports/")) {
    link.href = link.pathname + link.search + link.hash;
  }
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

async function checkResponse(response) {
  if (response.status === 401) location.replace("/login");
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const message = typeof error.detail === "string" ? error.detail : "The workspace could not complete the request.";
    throw Object.assign(new Error(message), { status: response.status });
  }
  return response;
}

async function send(path, body) {
  if (demonstration) throw new Error("Live requests are disabled during a demonstration.");
  return checkResponse(await fetch(path, body === undefined ? { cache: "no-store" } : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Study-Request": "1" }, body: JSON.stringify(body),
  }));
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

function renderGraph(which, data, selectSaved) {
  const canvas = byId(which + "-graph");
  if (graphs[which]) graphs[which].destroy();
  graphs[which] = null;
  canvas.replaceChildren();
  if (!data.nodes.length) return;
  const onSelect = selectSaved || ((id) => {
    if (!elevated) return;
    selectedId = id;
    if (which === "ask") window.location.hash = "graph";
    else renderInspector();
  });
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

function appendExplanation(item, numbers) {
  const paragraph = element("p", item.text);
  selectable(paragraph, liveSession, {kind:"commentary", index:byId("explanation").childElementCount}, item.text);
  for (const sourceId of item.citations) {
    if (!numbers.has(sourceId)) continue;
    const number = numbers.get(sourceId);
    const citation = element("a", String(number), "citation");
    citation.href = "#passage-" + sourceId;
    citation.setAttribute("aria-label", `Go to supporting passage ${number}`);
    paragraph.append(citationTooltip(citation, byId("passage-" + sourceId)?.dataset.citationTitle));
  }
  byId("explanation").append(paragraph);
}

function showCommentaryNotice(message) {
  const notice = byId("explanation-notice");
  notice.textContent = message;
  notice.hidden = !message;
  byId("explanation-card").hidden = !message && !byId("explanation").childElementCount;
}

function renderExplanation(paragraphs, numbers, notice = "", metadata = "") {
  byId("explanation").replaceChildren();
  byId("explanation-meta").textContent = metadata;
  for (const item of paragraphs) appendExplanation(item, numbers);
  showCommentaryNotice(notice);
}

function contextPassage(row, selected = false) {
  const item = element("div", "", "context-passage");
  const label = [selected && "Selected", row.passage_order && "Passage " + row.passage_order, row.reference];
  item.append(element("p", label.filter(Boolean).join(" · "), "context-label"));
  if (!selected) item.append(element("blockquote", row.text));
  return item;
}

function passageLocation(session, passage, edgeId, parent) {
  const details = element("details", "", "full-passage source-location");
  details.append(element("summary", edgeId ? "Locate graph excerpt" : "Locate passage"));
  const body = element("div");
  const control = element("label", "Passages on each side", "context-control");
  const count = element("select");
  for (let i = 0; i <= 10; i++) count.add(new Option(String(i), String(i)));
  count.value = String(parent?.context_window ?? parent?.settings.overrides?.context_window ?? 3);
  const initialWindow = count.value;
  control.append(count);
  const status = element("p");
  status.setAttribute("role", "status");
  const content = element("div");
  body.append(control, status, content);
  details.append(body);
  let version = 0;
  async function load() {
    const current = ++version;
    content.replaceChildren();
    if (!details.open) return;
    status.textContent = "Locating original passage…";
    try {
      const params = new URLSearchParams({ passage_id: passage.id, window: count.value });
      if (edgeId) params.set("edge_id", edgeId);
      if (parent?.branch_id) params.set("branch_id", parent.branch_id);
      const hit = demonstration ? demoContext(passage.id) : await request("/api/research/" + session + "/passage?" + params);
      if (current !== version || !details.open) return;
      const s = hit.source;
      const heading = s.inferred_heading ? "Inferred heading · " + s.inferred_heading
        : s.heading_path?.join(" › ") || s.section_label;
      const label = hit.archived ? "Original passage before splitting" : heading || "Unknown section";
      control.hidden = hit.archived || !s.passage_order;
      status.textContent = "";
      if (!control.hidden && count.value !== "0") {
        status.textContent = hit.before.length + " before · " + hit.after.length + " after";
      }
      content.append(element("strong", label));
      const reader = element("div", "", "context-reader");
      reader.tabIndex = 0;
      reader.setAttribute("role", "region");
      reader.setAttribute("aria-label", "Passage in context");
      const bindContext = (node, row) => selectable(node, parent || session, {
        kind:"context", passage_id:passage.id, edge_id:edgeId, window:Number(count.value), chunk_id:row.chunk_id
      });
      function nearby(row) {
        const block = contextPassage(row);
        bindContext(block.querySelector("blockquote"), row);
        reader.append(block);
      }
      hit.before.forEach(nearby);
      const selected = contextPassage({ ...s, reference: s.reference || s.title }, true);
      const text = element("blockquote");
      // The index counts Unicode code points, while JS string indices count UTF-16 units.
      const chars = Array.from(hit.text);
      const mark = element("mark", chars.slice(hit.start, hit.end).join(""));
      text.append(chars.slice(0, hit.start).join(""), mark, chars.slice(hit.end).join(""));
      bindContext(text, s);
      selected.append(text);
      reader.append(selected);
      hit.after.forEach(nearby);
      content.append(reader);
      if (s.section_id) content.append(element("p", "Section ID · " + s.section_id));
      content.append(element("p", "Source revision · " + s.source_revision));
      // Bring the start of the quotation into view without scrolling the workspace.
      reader.scrollTop = mark.getBoundingClientRect().top - reader.getBoundingClientRect().top - reader.clientHeight / 3;
    } catch (error) {
      if (current === version) status.textContent = error.message;
    }
  }
  details.addEventListener("toggle", load);
  count.addEventListener("change", load);
  const actions = document.createDocumentFragment();
  actions.append(details);
  if (!parent?.pruned_by) actions.append(delveButton(session, passage, edgeId, parent,
    () => count.value === initialWindow ? undefined : Number(count.value)));
  return actions;
}

function passageCard(passage, number, saved = false, session = liveSession, parent) {
  const card = element("article", "", "passage");
  card.id = (saved ? "saved-passage-" : "passage-") + passage.id;
  card.dataset.citationTitle = passage.title || "";
  const top = element("div", "", "passage-top");
  const heading = element("h3");
  heading.append(element("span", String(number).padStart(2, "0"), "citation-number"), sourceLink(passage));
  const acquisition = passage.source?.acquisition;
  const library = passage.quotation_only ? "Saved quotation" : acquisition ? "Shared by " + acquisition.owner : passage.collection === "personal" ? "My library" : "";
  const origin = passage.origin === "graph" ? element("span",
    [library, "Graph connection"].filter(Boolean).join(" · "), "origin graph-origin")
    : element("span", library || (passage.origin === "semantic" ? "Delve match" : "Search match"), "origin");
  top.append(heading, origin);
  card.append(top);
  if (saved && parent?.manual && Object.hasOwn(parent.manual, passage.id)) {
    card.append(element("strong", parent.manual[passage.id] ? "Manually included" : "Manually excluded", "manual-status"));
  }
  if (passage.source_deleted) {
    const source = passage.source;
    const locator = source.reference || source.chunk_id || passage.title;
    card.append(element("p", "Original source no longer available · " + locator, "passage-meta"));
  } else if (passage.access_revoked) {
    card.append(element("p", passage.quotation_only ? "Separate source access is required for additional text." : "Access withdrawn. This saved excerpt and its citation remain available.", "passage-meta"));
  }
  if (passage.detail) card.append(element("p", passage.detail, "passage-meta"));
  if (passage.source?.inferred_heading) {
    card.append(element("p", "Inferred heading · " + passage.source.inferred_heading, "passage-meta"));
  }
  const excerpt = !saved && mode === "live" && passage.quote.length > 460
    ? passage.quote.slice(0, 460).replace(/\s+\S*$/, "") : passage.quote;
  const quote = element("blockquote", excerpt);
  const owner = passage.source?.chunk_id && !passage.source_deleted && !passage.access_revoked && (parent || session);
  const spec = {kind:"passage", passage_id:passage.id};
  selectable(quote, owner, spec, passage.quote);
  if (excerpt.length < passage.quote.length) {
    const full = element("details", "", "full-passage");
    const rest = passage.quote.slice(excerpt.length).trimStart();
    full.append(element("summary", "Continue reading"),
      selectable(element("p", rest), owner, spec, passage.quote, passage.quote.length - rest.length));
    quote.append(full);
  }
  card.append(quote);
  if (session && passage.source?.chunk_id && !passage.access_revoked && !passage.source_deleted) {
    card.append(passageLocation(session, passage, null, parent));
  }
  if (!saved && session && !demonstration) card.append(peerLink("Inspect sources in History", "/" + session));
  if (saved) {
    card.tabIndex = -1;
    const source = passage.source || {};
    const details = element("details", "", "full-passage");
    details.append(element("summary", "Source details"));
    const path = source.heading_path?.map((label, index) => {
      const occurrence = source.heading_occurrences?.[index];
      return occurrence > 1 ? label + " (" + occurrence + ")" : label;
    }).join(" › ");
    for (const [label, value] of [
      ["Collection", passage.collection],
      ["Grant", acquisition?.grant_id],
      ["Access granted", acquisition && new Date(acquisition.granted_at).toLocaleString()],
      ["Excerpt saved", acquisition && new Date(acquisition.acquired_at).toLocaleString()],
      ["Reference", source.reference], ["Edition", source.edition], ["Date", source.date],
      ["Conference", source.conference], ["Date precision", source.date_precision], ["Compiler", source.compiler],
      ["Pages", source.page_start && [source.page_start, source.page_end].filter(Boolean).join("–")],
      ["Characters", source.start != null && [source.start, source.end].join("–")],
      ["Scan SHA-1", source.scan_sha1], ["Transcription revision", source.transcription_revision],
      ["Transcription", source.transcription],
      ["Document", source.document_id || source.talk_id], ["Chunk", source.chunk_id],
      ["Original title", source.original_title], ["Heading path", path],
      ["Section type", source.section_type], ["Section ID", source.section_id],
      ["Boundary evidence", source.boundary_evidence], ["Passage order", source.passage_order],
      ["Recovery model", source.section_model], ["Boundary page", source.boundary_page],
      ["Boundary paragraph", source.boundary_paragraph], ["Boundary offset", source.boundary_offset?.toString()],
      ["Lines", source.line_start && [source.line_start, source.line_end].join("–")],
      ["Source revision", source.source_revision],
      ["Passage", passage.id], ["Text SHA-256", source.text_sha256],
    ]) {
      if (value) details.append(element("p", label + " · " + value));
    }
    card.append(details);
    if (parent && !parent.pruned_by && !demonstration) passageTools(card, parent, passage);
  }
  return card;
}

function renderResult(result, append = false) {
  if (mode === "live") {
    editorResult = result;
    if (!append) selectedId = null;
    byId("graph-selection").replaceChildren();
    graphs.editor?.destroy();
    graphs.editor = null;
  }
  const passages = byId("passages");
  if (!append) passages.replaceChildren();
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
  for (const passage of result.passages.slice(passages.childElementCount)) {
    passages.append(passageCard(passage, numbers.get(passage.id)));
  }
  if (!append) renderExplanation(result.explanation, numbers, "", mode === "sample" ? count : "");
  renderGraph("ask", result.graph);
  showView();
  return numbers;
}

function itemsInEditor() {
  return editorResult ? [...editorResult.graph.nodes, ...editorResult.graph.edges] : [];
}

function labelFor(item, graph = editorResult.graph) {
  const node = (id) => graph.nodes.find((entry) => entry.id === id);
  function name(n) {
    if (n.kind === "entity" && graph.nodes.some(other => other.id !== n.id && other.label === n.label)) {
      return n.label + " · " + n.id.slice(7, 17);
    }
    return n.label;
  }
  return item.kind ? name(item) : `${name(node(item.source))} → ${item.label} → ${name(node(item.target))}`;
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
  const delve = graphDelveButton(liveSession, null, editorResult.graph, item);
  if (delve) inspector.append(delve);
  for (const sourceId of evidence) {
    const passage = editorResult.passages.find((row) => row.id === sourceId);
    if (!passage) continue;
    const source = mode === "live" ? element("a", passage.title) : sourceLink(passage);
    if (mode === "live") source.href = "#passage-" + sourceId;
    inspector.append(source);
    if (liveSession && passage.source?.chunk_id) {
      const edges = item.kind ? editorResult.graph.edges.filter(e => e.source === item.id || e.target === item.id) : [item];
      for (const edge of edges) {
        if (edge.spans?.some(s => s.passage_id === sourceId)) {
          inspector.append(passageLocation(liveSession, passage, edge.id));
        }
      }
    }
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

const researchStatuses = {
  running: "In progress", complete: "Complete", no_results: "No matches",
  partial: "Partial results", stopped: "Exploration stopped", failed: "Failed", interrupted: "Interrupted",
};

function graphCoverage({ covered, total }) {
  return covered.toLocaleString() + " of " + total.toLocaleString() + " passages";
}

function historyRow(session) {
  const row = element("details", "", "history-row");
  const entry = element("div", "", "history-entry");
  entry.dataset.session = session.session_id;
  const summary = element("summary");
  const title = element("span", "", "history-title");
  const date = new Date(session.created_at);
  const time = element("time", date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "medium" }));
  time.dateTime = session.created_at;
  title.append(time, element("span", session.question));
  const badge = element("span", researchStatuses[session.status], "history-status");
  badge.dataset.state = session.status;
  summary.append(title, badge);
  const fields = element("dl");
  const settings = session.settings;
  const names = (ids = []) => ids.map((id) => settings.import_titles?.[id] || collectionNames[id] || id).join(", ");
  const graph = !settings.expand ? "Off" : settings.follow_other_sources
    ? "Other permitted sources included" : "Selected sources only";
  for (const [label, value] of [
    ["Sources", [names(settings.collections), ...Object.values(settings.documents || {}).map(
      (doc) => (doc.grant ? "Shared by " + doc.grant.owner : "My library") + " · " + doc.title)].filter(Boolean).join(", ") || "None available"],
    ["Graph", graph],
    ...(settings.partial_graphs ? [["Partial graph coverage", Object.entries(settings.partial_graphs)
      .map(([key, coverage]) => names([key]) + " · " + graphCoverage(coverage)).join(" / ")]] : []),
    ...(settings.graph_documents ? [["Library graph scope",
      Object.values(settings.graph_documents).map((doc) => doc.title).join(", ")]] : []),
    ["Effort", settings.effort],
    ["Model used", session.model || "—"],
    ["Session ID", session.session_id],
  ]) {
    fields.append(element("dt", label), element("dd", value));
  }
  row.append(summary, fields);
  const actions = element("div", "", "history-actions");
  entry.append(row, actions);
  if (session.has_evidence || (session.has_record && session.status !== "running")) {
    const label = session.has_answer ? "Open answer" : session.has_evidence ? "Open evidence" : "Open run record";
    const open = element("a", label, "button quiet compact");
    open.href = "#history/" + session.session_id + (session.has_evidence ? "" : "/record");
    actions.append(open);
  } else {
    const message = session.status === "running" ? "Retrieving evidence…" : "No saved evidence";
    actions.append(element("span", message, "count"));
  }
  if (session.status !== "running") {
    const remove = element("button", "Delete", "button compact outline-danger");
    remove.type = "button";
    remove.setAttribute("aria-label", "Delete question · " + session.question);
    remove.onclick = () => confirmQuestionDeletion(session);
    actions.append(remove);
  }
  return entry;
}

function clearDeletedQuestion(session) {
  if (askOrigin?.session_id === session.session_id) setAskOrigin(null);
  if (liveSession !== session.session_id) return;
  const question = byId("question");
  if (question.value === session.question) question.value = "";
  clearAskResults();
}

function clearAskResults() {
  liveSession = editorResult = selectedId = null;
  renderExplanation([], new Map());
  for (const id of ["passages", "live-result-count", "graph-count", "editor-graph-count", "graph-selection",
                    "search-status"]) byId(id).replaceChildren();
  renderInspector();
  showError("search-error");
  showError("exploration-notice");
  for (const view of ["ask", "editor"]) {
    renderGraph(view, {nodes:[]});
    const empty = byId(view + "-graph-empty");
    empty.hidden = false;
    empty.textContent = "Search for a passage to see its connections.";
  }
  byId("passages-empty").hidden = false;
  byId("passages-empty").textContent = "Enter a question to find supporting passages.";
}

function newAsk() {
  const field = byId("question");
  const submitted = activeAsk?.question ?? editorResult?.question;
  if (field.value.trim() && field.value.trim() !== submitted?.trim() &&
      !window.confirm("Discard your unsent question and start a new Ask?")) return;
  if (activeAsk) {
    resetAskProgress();
    highlightMessage("Your previous Ask is still running. Keep this tab open and check History for results.");
  }
  clearAskResults();
  field.value = "";
  field.dispatchEvent(new Event("input"));
  function focusQuestion() {
    field.focus({preventScroll:true});
    field.scrollIntoView({block:"center"});
  }
  if (byId("ask-view").hidden) {
    window.addEventListener("hashchange", focusQuestion, {once:true});
    location.hash = "ask";
  } else {
    history.replaceState(history.state, "", "#ask");
    focusQuestion();
  }
}

let deletionPreview = 0;

async function confirmQuestionDeletion(session) {
  const preview = ++deletionPreview;
  const dialog = byId("delete-question-dialog");
  const confirm = byId("delete-question-confirm");
  const cancel = byId("delete-question-cancel");
  const impact = byId("delete-question-impact");
  const path = "/api/research/" + session.session_id + "/delete";
  const selection = {revision_id:session.revision_id};
  byId("delete-question-title").textContent = session.question;
  impact.textContent = "Checking this research session…";
  showError("delete-question-error");
  confirm.disabled = true;
  cancel.disabled = false;
  cancel.onclick = () => dialog.close();
  dialog.oncancel = event => { if (cancel.disabled) event.preventDefault(); };
  const current = () => dialog.open && preview === deletionPreview;
  dialog.showModal();
  try {
    const plan = await request(path + "-preview", selection);
    if (!current()) return;
    impact.replaceChildren();
    const list = element("ul");
    for (const [key, label] of Object.entries({
      branches:"Delve branches", recycled:"Branches in the Recycle Bin", versions:"Saved versions",
      notes:"Private notes", pins:"Pinned passages", syntheses:"Synthesis versions",
      assessments:"Authority assessments", publications:"Publication records",
      invitations:"Active invitations", shared_versions:"Shared versions and proposals",
      comments:"Review comments", decisions:"Review decisions"
    })) {
      if (plan.counts[key]) list.append(element("li", label + " · " + plan.counts[key]));
    }
    if (list.childElementCount) impact.append(list);
    if (plan.counts.shared_versions) {
      impact.append(element("p", "This also closes invitations from this session and removes its shared versions, proposals and review discussions."));
    }
    confirm.disabled = false;
    confirm.onclick = async () => {
      cancel.disabled = confirm.disabled = true;
      try {
        await request(path, {...selection, confirmation:plan.confirmation});
      } catch (error) {
        cancel.disabled = false;
        showError("delete-question-error", error.message);
        cancel.focus();
        return;
      }
      dialog.close();
      clearDeletedQuestion(session);
      if (location.hash === "#history") {
        const entry = byId("history-list").querySelector('[data-session="' + session.session_id + '"]');
        const next = entry?.nextElementSibling || entry?.previousElementSibling;
        entry?.remove();
        if (!next) await loadHistory();
        else peerInbox();
        highlightMessage("Question and research session permanently deleted.");
        (next?.querySelector("summary") || byId("history-refresh")).focus({preventScroll:true});
      }
    };
  } catch (error) {
    if (!current()) return;
    impact.replaceChildren();
    showError("delete-question-error", error.message);
  }
}

async function loadHistory(older = false) {
  const current = ++historyRequest;
  if (!older) peerInbox();
  const list = byId("history-list");
  const more = byId("history-more");
  const before = older && list.lastElementChild?.dataset.session;
  more.disabled = true;
  showError("history-message", "Loading questions…");
  try {
    const page = await request("/api/research" + (before ? "?before=" + encodeURIComponent(before) : ""));
    if (current !== historyRequest) return;
    if (!before) list.replaceChildren();
    list.append(...page.sessions.map(historyRow));
    more.hidden = !page.has_more;
    showError("history-message", list.childElementCount ? "" : "Your first live Ask question will appear here.");
  } catch (error) {
    if (current === historyRequest) showError("history-message", error.message);
  } finally {
    if (current === historyRequest) more.disabled = false;
  }
}

function savedCitation(id, number) {
  const passage = byId("saved-passage-" + id);
  if (!number || !passage) {
    return element("span", number ? `Unresolved citation ${number}` : "Unresolved citation", "unresolved-citation");
  }
  const citation = element("button", String(number), "citation");
  citation.type = "button";
  citation.setAttribute("aria-label", `Go to saved passage ${number}`);
  citation.addEventListener("click", () => {
    byId("saved-content").querySelector(".citation-return")?.remove();
    const back = element("button", "↑ Back to commentary", "button quiet compact citation-return");
    back.type = "button";
    back.addEventListener("click", () => {
      citation.focus();
      back.remove();
    });
    passage.append(back);
    passage.focus({ preventScroll: true });
    passage.scrollIntoView({ block: "start" });
  });
  return citationTooltip(citation, passage.dataset.citationTitle);
}

function renderSavedCommentary(session, numbers) {
  const answer = session.commentary;
  const paragraphs = byId("saved-paragraphs");
  paragraphs.replaceChildren();
  byId("saved-model").textContent = [answer?.model, answer?.authors?.join(", ")].filter(Boolean).join(" · ");
  byId("saved-answer").hidden = !answer;
  if (!answer) return;
  for (const item of answer.paragraphs) {
    const paragraph = element("p", item.text);
    selectable(paragraph, session, {kind:"commentary", index:answer.paragraphs.indexOf(item)}, item.text);
    paragraph.tabIndex = -1;
    paragraph.id = "saved-paragraph-" + (answer.paragraphs.indexOf(item) + 1);
    if (item.finding) {
      if (item.context) paragraphs.append(element("p", item.context));
      paragraphs.append(element("strong", item.finding[0].toUpperCase() + item.finding.slice(1)));
    }
    if (item.assessment) paragraphs.append(element("strong", "Starting excerpt · " + item.assessment));
    for (const id of item.citations) paragraph.append(savedCitation(id, numbers.get(id)));
    paragraphs.append(paragraph);
    if (item.finding) {
      const words = element("details", "", "finding-sources");
      words.append(element("summary", "Compare cited wording"));
      for (const pid of item.citations) {
        const source = session.result.passages.find(p => p.id === pid);
        if (source) words.append(element("strong", [source.title, source.detail].filter(Boolean).join(" · ")),
          selectablePassage(element("blockquote", source.quote), session, source));
      }
      paragraphs.append(words);
    }
  }
  const warning = answer.discussion_paragraph === null
    ? "Starting excerpt unaddressed. No explicit assessment of its relevance or limitations was recorded." : "";
  showError("saved-notice", [warning, answer.notice].filter(Boolean).join(" "));
}

function renderSavedConnections(result, numbers, session) {
  const graph = result.graph;
  const items = new Map([...graph.nodes, ...graph.edges].map((item) => [item.id, item]));
  const selection = byId("saved-selection");
  const support = byId("saved-support");
  selection.replaceChildren();
  support.replaceChildren();
  byId("saved-inspector").hidden = !items.size;
  byId("saved-jump").hidden = !items.size && byId("graph-scope").hidden;
  byId("saved-graph-count").textContent = `${graph.nodes.length} nodes · ${graph.edges.length} relationships`;
  for (const item of items.values()) selection.append(new Option(labelFor(item, graph), item.id));

  function inspect(id) {
    selection.value = id;
    graphs.saved?.elements().unselect();
    graphs.saved?.getElementById(id).select();
    const item = items.get(id);
    const edges = item.kind ? graph.edges.filter((edge) => edge.source === id || edge.target === id) : [item];
    support.replaceChildren();
    const delve = graphDelveButton(session.session_id, session, graph, item);
    if (delve) support.append(delve);
    if (!session.pruned_by && !demonstration && (item.kind === "entity" || !item.kind)) {
      support.append(noteButton(session, item.kind || "relationship", id, labelFor(item, graph)));
    }
    if (item.kind === "entity") support.append(element("p", item.type + " · " + item.id.slice(7, 17)));
    for (const edge of edges) {
      support.append(element("h3", labelFor(edge, graph)));
      if (edge.lead) support.append(element("p", "Claim under investigation · " +
        (edge.evidence.length ? "Check the original wording below." : "No direct support recorded.")));
      for (const path of edge.paths || []) {
        const seed = items.get(path[0]);
        if (!seed) continue;
        const initial = session.start?.entity?.id;
        let node = initial && seed.target === initial ? initial : seed.source;
        const labels = [items.get(node).label];
        for (const key of path) {
          const step = items.get(key);
          node = step.source === node ? step.target : step.source;
          labels.push(items.get(node).label);
        }
        support.append(element("p", "Found via " + labels.join(" → ")));
      }
      for (const pid of edge.evidence) {
        const span = edge.spans?.find((s) => s.passage_id === pid);
        const passage = result.passages.find(p => p.id === pid);
        if (span?.text) support.append(selectablePassage(element("blockquote", span.text), session, passage, edge.id));
        if (span && passage?.source?.chunk_id && !passage.access_revoked && !passage.source_deleted) {
          support.append(passageLocation(session.session_id, passage, edge.id, session));
        }
        const target = byId("saved-passage-" + pid);
        if (!target) {
          support.append(element("p", "Unresolved passage", "unresolved-citation"));
          continue;
        }
        const link = element("button", "Go to passage " + numbers.get(pid), "button quiet compact");
        link.dataset.support = pid;
        link.type = "button";
        link.addEventListener("click", () => target.focus());
        support.append(citationTooltip(link, passage?.title));
      }
    }
  }
  selection.onchange = () => inspect(selection.value);
  renderGraph("saved", graph, inspect);
  showGraphEmpty("saved", result);
  const focus = session.start?.entity?.id || (session.start?.kind === "relationship" && session.start.edge_id);
  if (selection.value) inspect(items.has(focus) ? focus : selection.value);
}

async function openEvidence(id) {
  const current = ++historyRequest;
  const content = byId("saved-content");
  content.hidden = true;
  showError("saved-message", "Opening saved evidence…");
  try {
    const hash = location.hash;
    const branch = hash.match(/\/branches\/([a-f0-9]{32})$/)?.[1];
    const path = "/api/research/" + id;
    const session = await request(path + (branch ? "/branches/" + branch : hash.endsWith("/record") ? "/record" : "/evidence"));
    const tree = session.result && await request(path + "/branches");
    if (current !== historyRequest || location.hash !== hash) return;
    const { result } = session;
    byId("saved-heading").textContent = session.question;
    displayAskOrigin(!branch && session.settings?.origin);
    byId("revision-panel").hidden = true;
    byId("notebook").hidden = true;
    byId("peer-panel").hidden = true;
    byId("authority-panel").hidden = true;
    byId("publication-panel").hidden = true;
    renderBranch(session);
    byId("research-tree").hidden = true;
    byId("saved-results").hidden = !result;
    if (!result) {
      byId("run-record").hidden = false;
      byId("saved-meta").textContent = researchStatuses[session.status] + " · No saved evidence";
      byId("saved-refresh").hidden = byId("saved-jump").hidden = true;
      renderRunRecord(session, new Map());
      content.hidden = false;
      showError("saved-message");
      byId("saved-heading").focus();
      return;
    }
    renderTree(session, tree);
    openNotebook(session, current);
    peerPanel(session, current);
    authorityPanel(byId("authority-panel"), session);
    publicationPanel(session);
    const date = new Date(branch ? session.created_at : session.acquired_at).toLocaleString();
    const meta = branch ? [branchStatuses[session.status], `Branch saved ${date}`, session.retrieval.preset + " effort", session.model]
      : [researchStatuses[session.status], `Evidence saved ${date}`, session.settings.effort + " effort"];
    if (result.progress && !branch) {
      const { hop, completed_batches, total_batches } = result.progress;
      meta.push(`Hop ${hop} · ${completed_batches}/${total_batches} batches complete`);
    }
    byId("saved-meta").textContent = meta.join(" · ");
    byId("saved-refresh").hidden = session.status !== "running";
    // Preserve the original numbering even if a cited passage is missing.
    const ids = session.commentary?.evidence_ids;
    const order = [...new Set([...(ids || session.search?.included || []), ...result.passages.map(p => p.id)])];
    const numbers = new Map(order.map((pid, i) => [pid, i + 1]));
    const matches = renderMatches(session, numbers);
    const other = result.passages.filter(p => !matches.has(p.id));
    byId("saved-count").textContent = String(other.length);
    byId("saved-empty").hidden = other.length > 0;
    byId("saved-passages").replaceChildren(...other.map((p) => passageCard(p, numbers.get(p.id), true, id, session)));
    renderSavedCommentary(session, numbers);
    if (!session.settings.fork_container) renderRevisions(session, current);
    if (session.search?.mode === "delve") renderReview(session, numbers);
    else renderRunRecord(session, numbers);
    byId("run-record").hidden = Boolean(session.credit && !session.run_record || session.settings.fork_container);
    content.hidden = false;
    const messages = [branch ? "Original Ask · " + session.original_question : result.graph_notice];
    if (!branch && session.status === "running") messages.push("Refresh progress to see the latest saved results.");
    if (session.status === "interrupted" || session.status === "failed") {
      messages.push("This search ended early. Only saved results are shown. It will not restart automatically.");
    }
    showError("saved-message", messages.filter(Boolean).join(" "));
    byId("saved-heading").focus({ preventScroll: true });
    window.scrollTo(0, 0);
    graphViews(session, tree, numbers);
  } catch (error) {
    if (current === historyRequest) showError("saved-message", error.message);
  }
}

function showView() {
  const isAccess = accessReviewer && location.hash === "#access";
  const isGraph = elevated && location.hash === "#graph";
  const isImports = importsEnabled && location.hash === "#imports";
  const isLibrary = mode === "live" && location.hash === "#library";
  const savedId = location.hash.match(/^#history\/([a-f0-9]{32})(?:\/record|\/branches\/[a-f0-9]{32})?$/)?.[1];
  const peerRoute = location.hash.match(/^#history\/(shared|review)\/([a-f0-9]{32})$/);
  const isHistory = mode === "live" && (location.hash === "#history" || Boolean(savedId || peerRoute));
  const enteringHistory = isHistory && (byId("history-view").hidden || byId("history-index").hidden);
  const view = isAccess ? "access" : isGraph ? "graph" : isImports ? "imports" : isHistory ? "history" : isLibrary ? "library" : "ask";
  byId("source-section").hidden = view !== "ask";
  byId("current-view").textContent = isAccess ? "Access requests" : isGraph ? byId("graph-nav-label").textContent
    : isImports ? "Imports" : isHistory ? "History" : isLibrary ? "My library" : "Ask";
  for (const link of document.querySelectorAll(".nav-link")) {
    byId(link.dataset.view + "-view").hidden = link.dataset.view !== view;
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (isAccess) {
    refreshAccess();
  } else if (isGraph) {
    if (editorResult && !graphs.editor) renderGraph("editor", editorResult.graph);
    else fitGraph("editor");
    if (!graphs.editor && !editorResult) byId("editor-graph").replaceChildren();
    const graph = editorResult?.graph;
    byId("editor-graph-count").textContent = graph?.nodes.length
      ? `${graph.nodes.length} nodes · ${graph.edges.length} relationships` : "";
    showGraphEmpty("editor", editorResult);
    renderInspector();
  } else if (isLibrary) {
    needsSources = true;
    byId("library-list").replaceChildren();
    byId("library-empty").hidden = true;
    showError("library-error");
    refreshLibrary();
  } else if (isImports) {
    needsSources = true;
    refreshImports();
  } else if (isHistory) {
    byId("history-index").hidden = Boolean(savedId || peerRoute);
    byId("peer-page").hidden = !peerRoute;
    byId("saved-view").hidden = !savedId;
    if (peerRoute) peerPage(peerRoute[1], peerRoute[2]);
    else if (savedId && (enteringHistory || byId("saved-view").dataset.session !== savedId)) {
      byId("saved-view").dataset.session = savedId;
      openEvidence(savedId);
    } else if (enteringHistory) loadHistory();
  } else {
    if (needsSources) loadLiveSources();
    fitGraph("ask");
    if (location.hash.startsWith("#passage-")) byId(location.hash.slice(1))?.scrollIntoView();
  }
}

const importLabels = {
  uploading: "Uploading", inbox: "In drop folder", received: "Received", ready: "Ready", preparing: "Preparing",
  waiting_vision: "Waiting for vision", waiting_speech: "Waiting for transcription",
  waiting_html: "Waiting for HTML review",
  queued: "Prepared", complete: "Complete", pending: "Waiting", running: "Running",
  done: "Complete", failed: "Failed", paused: "Paused", pausing: "Pausing",
  partial: "Partial", manual: "Ready to publish", publish_queued: "Publish queued",
};
const passageCount = new Intl.NumberFormat();
const passagePercent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });

function importCell(state, completed, total) {
  const cell = element("td");
  const badge = element("span", importLabels[state] || "Waiting", "import-badge");
  badge.dataset.state = state || "pending";
  cell.append(badge);
  if (Number.isInteger(completed) && total > 0) {
    const meter = element("progress", "", "import-meter");
    meter.setAttribute("aria-label", "Passages completed");
    meter.max = total;
    meter.value = completed;
    const fraction = completed / total;
    const percent = passagePercent.format(fraction < 1 ? Math.min(fraction, 0.999) : fraction);
    const counts = `${passageCount.format(completed)} / ${passageCount.format(total)} · ${percent}`;
    cell.append(meter, element("span", counts, "import-count"));
  } else if (state === "running" || state === "pausing") {
    const meter = element("progress", "", "import-meter");
    meter.setAttribute("aria-label", "Work in progress");
    cell.append(meter);
  }
  return cell;
}

function renderImports() {
  const savedIds = new Set(savedImports.map((item) => item.id));
  const rows = [...uploadingImports.filter((item) => !savedIds.has(item.id)), ...savedImports].map((item) => {
    const row = element("tr");
    const title = element("td", "", "import-name");
    const canOpen = item.has_original && item.kind !== "unsupported";
    const name = element(canOpen ? "a" : "strong", item.title || item.name);
    if (canOpen) {
      name.href = "/api/imports/" + encodeURIComponent(item.id) + "/source";
      name.target = "_blank";
      name.rel = "noopener noreferrer";
      if (item.kind === "html") name.title = "Download original HTML";
    }
    const details = [item.title && item.name, item.kind, item.passages && `${item.passages} ${item.passages === 1 ? "passage" : "passages"}`]
      .filter(Boolean).join(" · ");
    title.append(name, element("p", details, "import-detail"));
    if (item.source_url) {
      const link = element("a", "Open webpage");
      link.href = item.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const line = element("p", "", "import-detail");
      line.append(link);
      title.append(line);
    }
    if (item.progress) title.append(element("p", item.progress, "import-detail"));
    if (item.html_review) {
      const { kept, reviewed } = item.html_review;
      title.append(element("p", `HTML review kept ${passageCount.format(kept)} of ${passageCount.format(reviewed)} passages`, "import-detail"));
    }
    if (item.error) title.append(element("p", item.error, "import-problem"));
    const actions = element("td");
    const buttons = element("div", "", "import-row-actions");
    actions.append(buttons);
    if (item.can_pause) {
      const paused = item.paused || item.paused_by_queue;
      const label = paused ? "Resume" : "Pause";
      const name = item.title || item.name;
      const progress = updatingImports.get(item.id);
      const toggle = element("button", progress || label, "button quiet compact");
      toggle.type = "button";
      toggle.disabled = Boolean(progress);
      toggle.setAttribute("aria-label", label + " " + name);
      if (item.paused_by_queue) toggle.title = "Resume only this import";
      toggle.addEventListener("click", async () => {
        const progress = paused ? "Resuming…" : "Pausing…";
        updatingImports.set(item.id, progress);
        toggle.disabled = true;
        toggle.textContent = progress;
        showError("import-error");
        try {
          await request("/api/imports/" + encodeURIComponent(item.id) + "/pause", { paused: !paused });
          byId("import-message").textContent = paused ? `Resumed ${name}.` : `Paused ${name}.`;
          await refreshAfterImportChange();
        } catch (error) {
          showError("import-error", error.message);
        } finally {
          updatingImports.delete(item.id);
          renderImports();
        }
      });
      buttons.append(toggle);
    }
    if (item.has_original || item.state === "inbox" || item.state === "uploading") {
      const rename = element("button", "Rename", "button quiet compact");
      rename.type = "button";
      rename.setAttribute("aria-label", "Rename " + (item.title || item.name));
      rename.addEventListener("click", () => openImportRename(item));
      buttons.append(rename);
    }
    if (item.can_publish) {
      const publish = element("button", "Publish saved graph", "button quiet compact");
      publish.type = "button";
      publish.setAttribute("aria-label", "Publish saved graph for " + (item.title || item.name));
      publish.addEventListener("click", async () => {
        publish.disabled = true;
        showError("import-error");
        try {
          await request("/api/imports/" + encodeURIComponent(item.id) + "/publish", {});
          byId("import-message").textContent = "Neo4j publication queued for " + (item.title || item.name) + ".";
          await refreshAfterImportChange();
        } catch (error) {
          showError("import-error", error.message);
        } finally {
          publish.disabled = false;
        }
      });
      buttons.append(publish);
    }
    const failed = item.state === "failed" || Object.values(item.stages).includes("failed");
    const partial = item.stages.graph === "partial";
    if (item.id && (failed || partial) && item.kind !== "unsupported") {
      const button = element("button", partial ? "Retry missing passages" : "Retry", "button quiet compact");
      button.type = "button";
      button.addEventListener("click", async () => {
        try {
          await request("/api/imports/" + encodeURIComponent(item.id) + "/retry", {});
          byId("import-message").textContent = "Retry queued.";
          await refreshImports();
        } catch (error) {
          showError("import-error", error.message);
        }
      });
      buttons.append(button);
    }
    const counts = item.completed_passages || {};
    row.append(title, importCell(item.state), importCell(item.stages.graph, counts.graph, item.passages),
      importCell(item.stages.embeddings, counts.embeddings, item.passages), importCell(item.stages.neo4j), actions);
    return row;
  });
  byId("import-rows").replaceChildren(...rows);
  byId("import-empty").hidden = rows.length > 0;
  byId("import-table").hidden = rows.length === 0;
}

async function updateImportStatus() {
  try {
    const { imports, pipeline } = await request("/api/imports");
    savedImports = imports;
    importPipeline = pipeline;
    renderImportPipeline();
    renderImports();
  } catch (error) {
    showError("import-error", error.message);
  }
}

function refreshImports() {
  if (!importsEnabled || location.hash !== "#imports" || byId("tour").open) return;
  importRefresh ??= updateImportStatus().finally(() => { importRefresh = null; });
  return importRefresh;
}

async function refreshAfterImportChange() {
  await importRefresh;
  await refreshImports();
}

function canPauseQueues() {
  return ["ready", "degraded", "selected"].includes(importPipeline?.state);
}

function renderImportPipeline() {
  const badge = byId("import-pipeline-status");
  const toggle = byId("import-pipeline-toggle");
  const resume = byId("import-pipeline-resume");
  badge.hidden = toggle.hidden = !importPipeline;
  resume.hidden = !["degraded", "selected"].includes(importPipeline?.state);
  if (!importPipeline) return;
  const status = { ready: "Queues running", degraded: "Some queues stopped", offline: "Queues stopped",
    paused: "Queues paused", pausing: "Queues pausing", selected: "Only selected imports enabled" };
  badge.textContent = status[importPipeline.state];
  badge.dataset.state = importPipeline.state;
  toggle.textContent = canPauseQueues() ? "Pause queues" : "Resume queues";
  toggle.disabled = resume.disabled = changingImportPipeline;
}

async function setImportPipelinePaused(paused) {
  if (!importPipeline || changingImportPipeline) return;
  changingImportPipeline = true;
  renderImportPipeline();
  showError("import-error");
  const message = byId("import-message");
  message.textContent = paused ? "Pausing queues…" : "Resuming queues…";
  try {
    await request("/api/imports/pipeline", { paused });
    await refreshAfterImportChange();
    message.textContent = paused ? "Queued work will pause after current requests finish." : "Queues resumed.";
  } catch (error) {
    message.textContent = "";
    showError("import-error", error.message);
  } finally {
    changingImportPipeline = false;
    renderImportPipeline();
  }
}

function openImportRename(item) {
  renamingImport = item;
  const input = byId("rename-import-title");
  input.value = item.title || "";
  input.placeholder = item.name;
  showError("rename-import-error");
  byId("rename-import-dialog").showModal();
  input.select();
}

async function saveImportTitle(event) {
  event.preventDefault();
  const item = renamingImport;
  const title = byId("rename-import-title").value;
  const button = byId("rename-import-save");
  const dialog = byId("rename-import-dialog");
  showError("rename-import-error");
  if (item.upload) dialog.close();
  else button.disabled = true;
  try {
    const receipt = item.upload ? await item.upload : item;
    const base = item.personal ? "/api/library/" : "/api/imports/";
    const result = await request(base + encodeURIComponent(receipt.id) + "/title", { title });
    item.title = result.title;
    if (!item.upload && renamingImport === item) dialog.close();
    await (item.personal ? refreshLibrary() : refreshImports());
  } catch (error) {
    const target = item.personal ? "library-error" : "import-error";
    showError(!item.upload && dialog.open && renamingImport === item ? "rename-import-error" : target, error.message);
  } finally {
    if (!item.upload) button.disabled = false;
  }
}

async function sendImport(file) {
  byId("import-message").textContent = "Uploading " + file.name + "…";
  const response = await checkResponse(await fetch("/api/imports?filename=" + encodeURIComponent(file.name),
    { method: "POST", headers: { "X-Study-Request": "1" }, body: file }));
  return response.json();
}

async function uploadImports(files) {
  const button = byId("import-pick");
  if (!importsEnabled || button.disabled || !files.length) return;
  button.disabled = true;
  showError("import-error");
  let previous = Promise.resolve();
  uploadingImports = files.map((file) => {
    const item = { name: file.name, state: "uploading", stages: {} };
    item.upload = previous.then(() => sendImport(file)).then((receipt) => {
      Object.assign(item, receipt);
      renderImports();
      return receipt;
    });
    previous = item.upload.catch(() => {});
    return item;
  });
  renderImports();
  try {
    const results = await Promise.allSettled(uploadingImports.map((item) => item.upload));
    const problems = results.flatMap((result, index) => result.status === "rejected"
      ? [files[index].name + " — " + result.reason.message] : []);
    const sent = files.length - problems.length;
    byId("import-message").textContent = sent ? `${sent} ${sent === 1 ? "file" : "files"} added to the drop folder.` : "";
    if (problems.length) showError("import-error", problems.join(" "));
  } finally {
    uploadingImports = [];
    renderImports();
    await refreshImports();
    button.disabled = false;
    byId("import-files").value = "";
  }
}

async function submitImportUrl(event) {
  event.preventDefault();
  const personal = event.currentTarget.id === "library-url-form";
  const prefix = personal ? "library" : "import";
  const input = byId(prefix + "-web-url");
  const button = byId(prefix + "-url-submit");
  const message = byId(prefix + "-message");
  if (button.disabled) return;
  button.disabled = input.disabled = true;
  showError(prefix + "-error");
  message.textContent = "Fetching URL…";
  try {
    const receipt = await request(personal ? "/api/library/url" : "/api/imports/url", { url: input.value.trim() });
    if (personal) {
      message.textContent = receipt.duplicate ? "This copy is already in your library." : "Saved a private copy to your library.";
    } else {
      message.textContent = receipt.state === "received" ? "Webpage saved for HTML review." : "This webpage snapshot is already in Imports.";
    }
    input.value = "";
    await (personal ? refreshLibrary() : refreshImports());
  } catch (error) {
    message.textContent = "";
    showError(prefix + "-error", error.message);
  } finally {
    button.disabled = input.disabled = false;
  }
}

let libraryRequest = 0;
let libraryTimer;

function openSharing(item) {
  const dialog = byId("share-dialog");
  const form = byId("share-form");
  const username = byId("share-username");
  const list = byId("share-list");
  const path = "/api/library/" + item.id + "/grants";
  byId("share-title").textContent = item.title || item.name;
  form.reset();
  list.replaceChildren();
  dialog.showModal();

  async function update(action, body) {
    showError("share-error");
    for (const button of dialog.querySelectorAll("#share-add, #share-list button")) button.disabled = true;
    try {
      if (action) await request(action, body);
      const { grants } = await request(path);
      if (form.onsubmit !== grant) return;
      list.replaceChildren(...grants.map(({ recipient, granted_at, grant_id }) => {
        const row = element("div", "", "grant-row");
        const label = element("div", recipient);
        label.append(element("p", "Read only since " + new Date(granted_at).toLocaleString(), "dialog-note"));
        const revoke = element("button", "Revoke", "button quiet compact");
        revoke.setAttribute("aria-label", "Revoke access for " + recipient);
        revoke.onclick = () => update(path + "/" + grant_id + "/revoke", {});
        row.append(label, revoke);
        return row;
      }));
      if (!grants.length) list.append(element("p", "Only you have access.", "dialog-note"));
      if (action === path) form.reset();
    } catch (error) {
      if (form.onsubmit === grant) showError("share-error", error.message);
    } finally {
      if (form.onsubmit === grant) {
        for (const button of dialog.querySelectorAll("#share-add, #share-list button")) button.disabled = false;
      }
    }
  }

  function grant(event) {
    event.preventDefault();
    update(path, { recipient: username.value.trim() });
  }
  form.onsubmit = grant;
  update();
}

function confirmDocumentDeletion(item) {
  const dialog = byId("delete-document-dialog");
  const cancel = byId("delete-document-cancel");
  const remove = byId("delete-document-confirm");
  byId("delete-document-title").textContent = item.title || item.name;
  showError("delete-document-error");
  cancel.onclick = () => dialog.close();
  dialog.oncancel = (event) => { if (remove.disabled) event.preventDefault(); };
  remove.onclick = async () => {
    cancel.disabled = remove.disabled = true;
    showError("delete-document-error");
    try {
      const result = await request("/api/library/" + item.id + "/delete", { confirm: true });
      dialog.close();
      byId("library-message").textContent = result.status === "deleted" ? "Document permanently deleted." : "";
      needsSources = true;
      await refreshLibrary();
    } catch (error) {
      showError("delete-document-error", error.message);
    } finally {
      cancel.disabled = remove.disabled = false;
    }
  };
  dialog.showModal();
}

function documentRow(item) {
  const labels = { queued: "Queued", preparing: "Preparing", ready: item.searchable ? "Searchable" : "Indexing",
    failed: "Failed" };
  const row = element("article", "", "library-row");
  const description = element("div");
  const link = element("a", item.title || item.name);
  link.href = "/api/library/" + item.id + "/source";
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  const details = [item.title && item.name, item.name.split(".").pop().toUpperCase(),
    new Date(item.created_at).toLocaleDateString(), item.kind === "html" && "Download HTML",
    item.passages && passageCount.format(item.passages) + (item.passages === 1 ? " passage" : " passages")];
  description.append(link, element("p", details.filter(Boolean).join(" · "), "import-detail"));
  if (item.html_review) {
    const { kept, reviewed } = item.html_review;
    description.append(element("p", `HTML review kept ${kept} of ${reviewed} passages.`, "import-detail"));
  }
  const retryGraph = ["partial", "failed"].includes(item.graph);
  if (item.graph) {
    const progress = item.graph_completed == null ? ""
      : ` · ${passageCount.format(item.graph_completed)} of ${passageCount.format(item.passages)} passages`;
    const graphLabel = {
      pending: "Graph queued", running: "Extracting graph" + progress, paused: "Graph paused",
      publishing: "Publishing graph", ready: "Graph ready", partial: "Graph incomplete" + progress,
      failed: "Graph processing failed",
    };
    description.append(element("p", graphLabel[item.graph], retryGraph ? "import-problem" : "import-detail"));
  }
  if (item.source_url) {
    const line = element("p", "", "import-detail");
    const original = sourceLink({ url: item.source_url, title: "Open original on " + new URL(item.source_url).hostname });
    line.append(original);
    description.append(line);
  }
  if (item.notice) description.append(element("p", item.notice, item.state === "failed" ? "import-problem" : "import-detail"));
  const badge = element("span", labels[item.state], "import-badge");
  badge.dataset.state = item.state === "ready" && !item.searchable ? "preparing" : item.state;
  if (item.shared_by) {
    description.append(element("p", "Shared by " + item.shared_by + " · Read only since " +
      new Date(item.granted_at).toLocaleString(), "import-detail"));
    row.append(description, badge);
    return row;
  }
  const rename = element("button", "Rename", "button quiet compact");
  rename.type = "button";
  rename.setAttribute("aria-label", "Rename " + link.textContent);
  rename.onclick = () => openImportRename({ ...item, personal: true });
  const actions = element("div", "", "import-row-actions");
  const share = element("button", "Share", "button quiet compact");
  share.type = "button";
  share.setAttribute("aria-label", "Share " + link.textContent);
  share.onclick = () => openSharing(item);
  actions.append(rename, share);
  if (item.state === "failed" || retryGraph) {
    const retry = element("button", retryGraph ? "Retry graph" : "Retry", "button quiet compact");
    retry.type = "button";
    retry.onclick = async () => {
      retry.disabled = true;
      showError("library-error");
      try {
        await request("/api/library/" + item.id + "/retry", {});
        await refreshLibrary();
      } catch (error) {
        showError("library-error", error.message);
        retry.disabled = false;
      }
    };
    actions.append(retry);
  }
  const remove = element("button", "Delete", "button quiet compact delete-document");
  remove.type = "button";
  remove.setAttribute("aria-label", "Delete " + link.textContent);
  remove.onclick = () => confirmDocumentDeletion(item);
  actions.append(remove);
  row.append(description, badge, actions);
  return row;
}

async function refreshLibrary() {
  if (location.hash !== "#library" || byId("tour").open) return;
  clearTimeout(libraryTimer);
  const current = ++libraryRequest;
  try {
    const { documents, deleting } = await request("/api/library");
    if (current !== libraryRequest || location.hash !== "#library") return;
    byId("library-list").replaceChildren(...documents.map(documentRow));
    byId("library-cleanup").hidden = !deleting;
    byId("library-empty").hidden = Boolean(documents.length || deleting);
    if (deleting || documents.some((item) => item.searchable ? !["partial", "failed", "ready"].includes(item.graph)
      : item.state !== "failed")) {
      libraryTimer = setTimeout(refreshLibrary, 1500);
    }
  } catch (error) {
    if (current === libraryRequest) showError("library-error", error.message);
  }
}

async function uploadPersonal(files) {
  const pick = byId("library-pick");
  if (!files.length || pick.disabled) return;
  pick.disabled = true;
  const message = byId("library-message");
  const errors = [];
  let added = 0;
  let duplicates = 0;
  showError("library-error");
  try {
    for (const file of files) {
      message.textContent = "Uploading " + file.name + "…";
      try {
        const response = await checkResponse(await fetch("/api/library", {
          method: "POST", body: file,
          headers: { "X-Study-Request": "1", "X-Study-Filename": encodeURIComponent(file.name) },
        }));
        if ((await response.json()).duplicate) duplicates++;
        else added++;
        await refreshLibrary();
      } catch (error) {
        errors.push(file.name + " · " + error.message);
      }
    }
    message.textContent = [added && `${added} added to your library.`, duplicates && `${duplicates} already in your library.`]
      .filter(Boolean).join(" ");
    if (errors.length) showError("library-error", errors.join(" "));
  } finally {
    pick.disabled = false;
    byId("library-files").value = "";
  }
}

function bindFileDrop(prefix, upload) {
  const drop = byId(prefix + "-drop");
  const input = byId(prefix + "-files");
  byId(prefix + "-pick").addEventListener("click", () => input.click());
  input.addEventListener("change", () => upload(Array.from(input.files)));
  drop.addEventListener("dragover", (event) => {
    event.preventDefault();
    drop.classList.add("is-dragging");
  });
  drop.addEventListener("dragleave", (event) => {
    if (!drop.contains(event.relatedTarget)) drop.classList.remove("is-dragging");
  });
  drop.addEventListener("drop", (event) => {
    event.preventDefault();
    drop.classList.remove("is-dragging");
    upload(Array.from(event.dataTransfer.files));
  });
}

function bindImports() {
  bindFileDrop("import", uploadImports);
  byId("import-url-form").addEventListener("submit", submitImportUrl);
  byId("import-refresh").addEventListener("click", refreshImports);
  byId("import-pipeline-toggle").addEventListener("click", () => {
    setImportPipelinePaused(canPauseQueues());
  });
  byId("import-pipeline-resume").addEventListener("click", () => setImportPipelinePaused(false));
  window.setInterval(refreshImports, 3500);
}

function updateGraphOptions() {
  const disabled = !byId("expand-graph").checked;
  byId("follow-other-sources").disabled = disabled;
  byId("ask-effort").disabled = disabled;
}

async function stopExploration() {
  const button = byId("stop-exploration");
  const searchId = explorationId;
  if (!searchId || button.disabled) return;
  button.disabled = true;
  button.textContent = "Stopping…";
  try {
    await request("/api/search/stop", { search_id: searchId });
  } catch (error) {
    if (searchId !== explorationId) return;
    showError("search-error", error.message);
    button.disabled = false;
    button.textContent = "Stop exploration";
  }
}

function resetAskProgress() {
  activeAsk = explorationId = null;
  byId("ask-worker-status").hidden = true;
  byId("ask-worker-status").textContent = "";
  byId("stop-exploration").hidden = true;
  if (mode === "live") byId("explanation-title").textContent = "Commentary";
  byId("ask-label").textContent = "Ask";
  byId("ask-button").disabled = byId("source-filters").hidden;
}

async function submitSearch(event) {
  event.preventDefault();
  if (activeAsk) return;
  showError("search-error");
  const selected = [...document.querySelectorAll("#source-filters input:checked")];
  const collections = selected.filter((input) => input.name === "collection").map((input) => input.value);
  const document_ids = selected.filter((input) => input.name === "document").map((input) => input.value);
  if (!selected.length) {
    showError("search-error", "Select at least one source to search.");
    return;
  }
  const button = byId("ask-button");
  const ask = {question: byId("question").value};
  activeAsk = ask;
  const workerStatus = byId("ask-worker-status");
  const stop = byId("stop-exploration");
  const graphNotice = byId("exploration-notice");
  graphNotice.hidden = true;
  stop.disabled = false;
  stop.textContent = "Stop exploration";
  button.disabled = true;
  byId("ask-label").textContent = "Searching…";
  byId("search-status").textContent = "Searching passages.";
  let numbers;
  let waitingForCommentary = false;
  let commentaryStatus = "Preparing commentary…";
  let streamedParagraphs = 0;
  try {
    for await (const update of searchUpdates({
      question: ask.question,
      origin: askOrigin || undefined,
      collections,
      document_ids,
      expand: byId("expand-graph").checked,
      effort: byId("ask-effort").value,
      follow_other_sources: byId("expand-graph").checked && byId("follow-other-sources").checked,
      ...(byId("ask-model").value ? { model: byId("ask-model").value } : {}),
    })) {
      // Keep reading a previous Ask so the server can finish saving it to History.
      if (activeAsk !== ask) continue;
      if (update.type === "access_changed") {
        showError("search-error", update.notice);
        byId("search-status").textContent = update.notice;
        if (numbers) {
          showGraphEmpty("ask", editorResult);
          showCommentaryNotice("Open History to review what was saved before access changed.");
        }
        await loadLiveSources();
        return;
      }
      if (update.type === "retrieval") {
        setAskOrigin(null);
        liveSession = update.session_id;
        numbers = renderResult(update.result);
        waitingForCommentary = mode === "live" && numbers.size > 0;
        explorationId = update.search_id;
        if (explorationId) {
          stop.hidden = false;
          byId("ask-label").textContent = "Exploring…";
          byId("ask-graph-empty").textContent = "Looking for graph connections…";
        }
      } else if (update.type === "exploration_progress") {
        const parts = [`Hop ${update.hop} of ${update.max_hops}`];
        if (update.total_batches) {
          parts.push(`${update.completed_batches}/${update.total_batches} batches complete`);
          if (Number.isInteger(update.active_workers) && update.active_workers > 0) {
            parts.push(`${update.active_workers} in progress`);
          }
        } else {
          parts.push("Finding connections…");
        }
        parts.push(`${update.evidence_found} new passage${update.evidence_found === 1 ? "" : "s"}`);
        workerStatus.hidden = false;
        workerStatus.textContent = parts.join(" · ");
        byId("search-status").textContent = workerStatus.textContent;
      } else if (update.type === "hop") {
        numbers = renderResult(update.result, true);
      } else if (update.type === "writing") {
        explorationId = null;
        stop.hidden = true;
        showGraphEmpty("ask", editorResult);
        graphNotice.textContent = update.notice;
        graphNotice.hidden = !update.notice;
        byId("explanation-title").textContent = update.message;
        byId("ask-label").textContent = "Writing…";
        byId("search-status").textContent = update.message;
        workerStatus.hidden = true;
        showCommentaryNotice("Preparing commentary…");
      } else if (update.type === "status") {
        commentaryStatus = update.message;
        byId("search-status").textContent = update.message;
        if (waitingForCommentary) showCommentaryNotice(update.message);
      } else if (update.type === "commentary_paragraph" && waitingForCommentary) {
        byId("explanation-title").textContent = "Commentary";
        appendExplanation(update.paragraph, numbers);
        byId("explanation-meta").textContent = update.model;
        streamedParagraphs++;
        commentaryStatus = "Receiving commentary…";
        showCommentaryNotice(commentaryStatus);
        byId("search-status").textContent = `Commentary paragraph ${streamedParagraphs} ready.`;
      } else if (update.type === "commentary_heartbeat" && waitingForCommentary) {
        const elapsed = `${commentaryStatus} · ${update.elapsed_seconds}s elapsed`;
        showCommentaryNotice(elapsed);
      } else if (update.type === "commentary" && numbers) {
        for (const paragraph of update.explanation.slice(streamedParagraphs)) appendExplanation(paragraph, numbers);
        if (update.model) byId("explanation-meta").textContent = update.model;
        showCommentaryNotice(update.notice);
        waitingForCommentary = false;
        byId("search-status").textContent = update.notice || "Cited commentary ready.";
      }
    }
    if (activeAsk === ask && (waitingForCommentary || !numbers)) throw new Error("The search connection was interrupted.");
  } catch (error) {
    if (activeAsk !== ask) return;
    if (mode === "live" && [404, 409].includes(error.status)) await loadLiveSources();
    if (activeAsk !== ask) return;
    if (waitingForCommentary) {
      const notice = "The connection was interrupted. Open History to review the saved results.";
      if (explorationId) showGraphEmpty("ask", editorResult);
      showCommentaryNotice(notice);
      byId("search-status").textContent = notice;
    } else {
      showError("search-error", error.message);
      byId("search-status").textContent = "";
    }
  } finally {
    if (activeAsk === ask) resetAskProgress();
    if (location.hash === "#history") loadHistory();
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

async function signOut() {
  const button = byId("sign-out");
  button.disabled = true;
  try {
    await send("/api/auth/logout", {});
    location.replace("/login");
  } catch (error) {
    showError("workspace-error", error.message);
    button.disabled = false;
  }
}

function renderSources(workspace) {
  collectionNames = workspace.collections;
  const sources = Object.entries(workspace.collections);
  const imports = sources.filter(([id]) => id.startsWith("imported:"));
  const documents = Object.entries(workspace.documents || {});
  const filters = byId("source-filters");
  const previous = new Map([...filters.querySelectorAll("input")].map((input) => [input.value, input.checked]));
  filters.replaceChildren();
  filters.hidden = !sources.length && !documents.length;
  byId("ask-button").disabled = filters.hidden || Boolean(activeAsk);
  const notice = byId("source-notice");
  notice.textContent = workspace.collections_notice || (filters.hidden ? "No sources are ready to search yet." : "");
  notice.hidden = !notice.textContent;

  function group(title, kind, entries) {
    if (!entries.length) return;
    const inputs = [];
    const labels = entries.map(([id, name]) => {
      const label = element("label", "", "source-option");
      const input = element("input");
      input.type = "checkbox";
      input.name = kind;
      input.value = id;
      input.checked = previous.get(id) ?? (kind === "collection");
      inputs.push(input);
      const text = element("span", name);
      const coverage = kind === "collection" && workspace.partial_graphs?.[id];
      if (coverage) {
        const detail = element("small", "Partial graph · " + graphCoverage(coverage), "source-coverage");
        const missing = coverage.total - coverage.covered;
        label.title = "All passages are searchable. " + missing.toLocaleString() +
          (missing === 1 ? " passage lacks" : " passages lack") + " graph data.";
        text.append(detail);
      }
      label.append(input, text);
      return label;
    });
    if (documents.length || imports.length) {
      const heading = element("div", title, "source-heading");
      const toggle = element("button");
      toggle.type = "button";
      function update() {
        const action = inputs.some((input) => input.checked) ? "Clear" : "Select all";
        toggle.textContent = action;
        toggle.setAttribute("aria-label", action + " " + title);
      }
      toggle.onclick = () => {
        const checked = !inputs.some((input) => input.checked);
        for (const input of inputs) input.checked = checked;
        update();
      };
      for (const input of inputs) input.onchange = update;
      update();
      heading.append(toggle);
      filters.append(heading);
    }
    filters.append(...labels);
  }
  const shared = workspace.shared_documents || {};
  group("My library", "document", documents.filter(([id]) => !shared[id]));
  group("Shared with me", "document", documents.filter(([id]) => shared[id])
    .map(([id, title]) => [id, title + " · " + shared[id]]));
  group("Central sources", "collection", sources.filter(([id]) => !id.startsWith("imported:")));
  group("Imported files", "collection", imports);
}

async function loadLiveSources() {
  needsSources = false;
  try {
    renderSources(await request("/api/workspace"));
  } catch (error) {
    needsSources = true;
    showError("workspace-error", error.message);
  }
}

async function start() {
  bindHighlights();
  byId("ask-form").addEventListener("submit", submitSearch);
  byId("history-refresh").addEventListener("click", () => loadHistory());
  byId("history-more").addEventListener("click", () => loadHistory(true));
  byId("saved-refresh").addEventListener("click", () => openEvidence(byId("saved-view").dataset.session));
  byId("saved-jump").addEventListener("click", () => byId("saved-graph-heading").focus());
  byId("expand-graph").addEventListener("change", updateGraphOptions);
  byId("stop-exploration").addEventListener("click", stopExploration);
  updateGraphOptions();
  byId("sign-out").addEventListener("click", signOut);
  byId("preview-button").addEventListener("click", previewRemoval);
  byId("graph-selection").addEventListener("change", (event) => {
    selectedId = event.target.value;
    renderInspector();
  });
  for (const button of document.querySelectorAll("[data-fit]")) {
    button.addEventListener("click", () => fitGraph(button.dataset.fit));
  }
  window.addEventListener("resize", () => {
    if (location.hash.startsWith("#history/")) fitGraph("saved");
    else fitGraph(elevated && location.hash === "#graph" ? "editor" : "ask");
  });
  window.addEventListener("hashchange", showView);
  window.addEventListener("pageshow", (event) => { if (event.persisted) location.reload(); });
  try {
    needsSources = location.hash.startsWith("#history") || ["#library", "#access"].includes(location.hash);
    const workspace = await request(needsSources ? "/api/workspace?catalog=false" : "/api/workspace");
    const role = workspace.user?.role;
    if (role !== "normal" && role !== "elevated") {
      throw new Error("The server did not provide your account role. Reload the page after the web service restarts.");
    }
    mode = workspace.mode;
    window.setupTutorials?.();
    elevated = role === "elevated";
    if (elevated) {
      try {
        const { pending } = await request("/api/auth/requests/count");
        if (Number.isInteger(pending)) {
          accessReviewer = true;
          setupAccess(pending);
        }
      } catch (error) {
        showError("workspace-error", "Could not check access requests. " + error.message);
      }
    }
    byId("graph-nav").hidden = !elevated;
    byId("inspect-graph").hidden = !elevated;
    byId("sign-out").hidden = false;
    importsEnabled = elevated && Boolean(workspace.imports);
    if (importsEnabled) {
      byId("imports-nav").hidden = false;
      bindImports();
    }
    const isSample = mode === "sample";
    byId("history-nav").hidden = isSample;
    byId("library-nav").hidden = isSample;
    byId("rename-import-form").addEventListener("submit", saveImportTitle);
    if (!isSample) {
      byId("new-ask").hidden = false;
      byId("new-ask").addEventListener("click", newAsk);
      byId("library-files").accept = byId("import-files").accept;
      bindFileDrop("library", uploadPersonal);
      byId("library-url-form").addEventListener("submit", submitImportUrl);
      byId("library-refresh").addEventListener("click", () => {
        showError("library-error");
        refreshLibrary();
      });
    }
    if (isSample) needsSources = false;
    byId("other-sources-control").hidden = isSample;
    byId("effort-control").hidden = isSample;
    if (workspace.models) {
      delveCatalog = workspace.delve;
      const selector = byId("ask-model");
      for (const [id, title] of Object.entries(workspace.models)) {
        const option = element("option", title);
        option.value = id;
        selector.append(option);
      }
      selector.value = workspace.default_model;
      byId("ask-model-control").hidden = false;
    }
    byId("explanation-title").textContent = isSample ? "Explanation" : "Commentary";
    byId("workspace-mode").textContent = isSample ? "Sample data" : "Live search";
    byId("workspace-mode").dataset.mode = mode;
    byId("workspace-mode").hidden = false;
    if (isSample) byId("graph-heading").textContent = "Explore the sample graph";
    byId("editor-graph-heading").textContent = isSample ? "Sample graph" : "Connections";
    for (const label of document.querySelectorAll(".entity-label")) label.textContent = isSample ? "Topic" : "Entity";
    for (const label of document.querySelectorAll(".book-legend")) label.hidden = isSample;
    if (!needsSources) renderSources(workspace);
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

if (demonstration) byId("new-ask").hidden = false;
else start();
