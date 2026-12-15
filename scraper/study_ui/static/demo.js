"use strict";

// Runs only inside the tutorial frame. Rebuild each scene from a clean workspace,
// so going backwards, skipping and resuming have exactly the same starting point.
const pristine = document.body.cloneNode(true);
let recording;

function demoSelector(value) {
  return value.replace(/\{(\w+)\}/g, (_, key) => recording[key]?.branch_id ?? recording[key])
    .replaceAll("[href", "[data-destination");
}

function practiceGraph(id, advance, signal) {
  const graph = graphs.saved;
  if (!graph) return;
  const select = event => { if (event.target.id() === id) advance(); };
  graph.on("tap", "node", select);
  signal.addEventListener("abort", () => graph.off("tap", "node", select), {once:true});
}

function focusDemoGraph() {
  const graph = graphs.saved;
  if (!graph) return;
  graph.resize();
  if (byId("graph-scope").value === "combined") return fitGraph("saved");
  const link = graph.getElementById(recording.relationship);
  const pair = link.connectedNodes();
  graph.fit(pair.union(link), 30);
}

function demoContext(pid) {
  if (pid !== recording.context.passage_id) throw new Error("Unknown recorded passage");
  return recording.context;
}

function exampleSession(key) {
  const row = recording[key];
  const passages = row.ids.map(id => recording.passages[id]);
  return { ...row, result: { passages, graph: row.graph }, session_id: "alma", excluded: [] };
}

function exampleReview(session, state) {
  const data = recording;
  const panel = byId("revision-panel");
  panel.hidden = false;
  panel.append(element("h2", "Evidence review"));
  if (state === "versions") {
    const versions = [data.before, data.after].map(v => ({...v, passages: session.result.passages}));
    const columns = element("div", "", "review-columns");
    versions.forEach((v, i) => {
      const article = versionView(v, versions[1-i], data.after.included);
      article.prepend(element("strong", i ? "Revised commentary" : "Original commentary", "manual-status"));
      columns.append(article);
    });
    panel.append(columns);
  } else if (state === "changed") {
    panel.append(element("strong", "Evidence changed", "manual-status"),
      element("p", "The saved commentary still uses its earlier selection. Revise when ready."));
    const button = reviewButton("Revise commentary", () => {}, true);
    button.dataset.revise = "";
    panel.append(button);
  } else {
    reviewSelection(panel, session, data.review, new Map(session.result.passages.map(p => [p.id, p])));
    for (const details of panel.querySelectorAll("details")) details.open = true;
    const row = panel.querySelector('[data-pid="' + data.excluded + '"]');
    if (state !== "exclude") row.append(wording(data.passages[data.excluded]));
    row.querySelector("input").checked = state === "checked";
  }
}

async function exampleHistory(state) {
  const d = recording;
  const root = exampleSession("root");
  byId("history-index").hidden = state !== "index";
  byId("saved-view").hidden = state === "index";
  if (state === "index") {
    byId("history-list").append(historyRow({...root, has_evidence: true, has_answer: true}));
    return;
  }
  const primary = ["first", "decision", "match", "subtree", "exclude", "inspect", "checked", "changed", "versions"];
  const scene = notebookScene(state);
  const session = scene?.session || (state === "second" ? exampleSession("second") : primary.includes(state) ? exampleSession("first") : root);
  const tree = scene?.tree || (state === "bin" ? d.bin : state === "subtree" ? d.subtree : d.tree);
  const numbers = new Map(session.result.passages.map((p, i) => [p.id, i + 1]));
  byId("saved-heading").textContent = session.question;
  byId("saved-content").hidden = false;
  renderTree(session, tree);
  if (tree.recycle_bin.length) byId("recycle-bin").open = true;
  renderBranch(session);
  const matches = renderMatches(session, numbers);
  const others = session.result.passages.filter(p => !matches.has(p.id));
  byId("saved-passages").replaceChildren(...others.map(p => passageCard(p, numbers.get(p.id), true, "alma", session)));
  byId("saved-count").textContent = others.length;
  renderSavedCommentary(session, numbers);
  byId("run-record").hidden = !session.search;
  if (session.search) renderReview(session, numbers);
  if (scene) await exampleNotebook(scene, state);
  if (/^(share|merge|proposal)-/.test(state)) examplePeer(state);
  if (state.startsWith("authority-")) exampleAuthority(state);
  if (state.startsWith("publish-")) examplePublication(state);
  if (state === "decision") {
    byId("run-record").open = true;
    const row = byId("run-body").querySelector('[data-pid="' + d.excluded + '"]');
    row.prepend(element("strong", "Excluded · " + d.passages[d.excluded].title),
      element("blockquote", d.passages[d.excluded].quote));
  }
  if (["exclude", "inspect", "checked", "changed", "versions"].includes(state)) exampleReview(session, state);
  if (state === "dialog") {
    await openDelve("alma", root, d.passages[d.seed]);
    byId("delve-question").value = d.first.question;
  }
  if (["faith", "select", "edge", "combined"].includes(state)) {
    if (state === "faith") {
      // Lead with the relationship used in the next lesson, ahead of short mentions.
      const edges = session.result.graph.edges;
      session.result.graph = {...session.result.graph, edges: [...edges].sort((a,b) =>
        Number(b.id === d.relationship) - Number(a.id === d.relationship))};
    }
    graphViews(session, tree, numbers);
    const selection = byId("saved-selection");
    if (state === "combined") {
      byId("graph-scope").value = "combined";
      byId("saved-graph-heading").textContent = "Combined connections";
      renderCombined(session, d.combined, tree);
      selection.value = "quote-" + d.shared;
    } else {
      selection.value = state === "edge" ? d.relationship : state === "select" ? "passage-" + d.seed : d.faith;
    }
    if (!selection.value) throw new Error("Missing graph item");
    selection.onchange();
    if (state === "faith" || state === "edge") {
      const support = byId("saved-support");
      const heading = support.querySelector("h3"), quote = support.querySelector("blockquote");
      support.prepend(heading, quote);
    }
    if (state === "combined") {
      const support = byId("saved-support");
      const heading = support.querySelector("strong");
      // Put both routes within reach even on a phone.
      const links = [...support.querySelectorAll(".contributor-link")];
      support.prepend(heading, ...links.flatMap(link => [link, link.nextElementSibling]));
    }
  }
}

async function renderDemonstration(step, data) {
  recording = data;
  notebookView = null;
  for (const id of Object.keys(graphs)) {
    graphs[id]?.destroy();
    graphs[id] = null;
  }
  document.querySelector("dialog[open]")?.close();
  document.body.replaceWith(pristine.cloneNode(true));
  document.body.dataset.scene = step.state;
  for (const live of document.querySelectorAll('[role="status"], [aria-live]')) live.setAttribute("aria-live", "off");
  for (const field of document.querySelectorAll('textarea, input[type="url"]')) field.readOnly = true;
  mode = "live";
  liveSession = "alma";
  delveCatalog = data.catalog;
  const {view, state} = step;
  for (const link of document.querySelectorAll(".nav-link")) {
    link.hidden = !["ask", "history", "library"].includes(link.dataset.view);
    byId(link.dataset.view + "-view").hidden = link.dataset.view !== view;
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  byId("current-view").textContent = {ask: "Ask", history: "History", library: "My library"}[view];
  byId("source-section").hidden = view !== "ask";
  byId("other-sources-control").hidden = byId("effort-control").hidden = byId("ask-model-control").hidden = false;
  byId("ask-model").add(new Option("Gemma 4 E4B", data.root.model));
  const personal = ["choose", "limited"].includes(state);
  renderSources({collections: {[data.book]: "Book of Mormon"}, documents: personal ? {practice: data.library.title} : {}});
  if (view === "ask") {
    document.querySelector(".research-method").open = state === "method";
    if (state !== "method") byId("question").value = data.root.question;
    if (personal) {
      document.querySelector('[name="collection"]').checked = false;
      document.querySelector('[name="document"]').checked = state === "limited";
      for (const input of document.querySelectorAll("#source-filters input")) input.onchange();
    }
    if (["results","context"].includes(state)) {
      const session = exampleSession("root");
      renderResult({...session.result, explanation: session.commentary.paragraphs});
      if (state === "context") {
        const card = byId("passage-" + data.seed);
        const details = card.querySelector(".source-location");
        details.querySelector("select").value = "2";
        details.open = true;
      }
    }
  } else if (view === "history") {
    await exampleHistory(state);
  } else if (view === "library") {
    if (state === "import") byId("library-web-url").value = data.library.source_url;
    else {
      byId("library-list").append(documentRow(data.library));
      byId("library-empty").hidden = true;
    }
  }
  // Remove all navigable URLs, including middle-click and context menu paths.
  for (const link of document.querySelectorAll("a[href]")) {
    link.dataset.destination = link.getAttribute("href");
    link.removeAttribute("href");
  }
  for (const el of document.querySelectorAll("button, input, select, textarea, summary, [tabindex]")) el.tabIndex = -1;
}

function demoElements(step) {
  const target = document.querySelector(demoSelector(step.target));
  const action = step.action && (target?.matches(demoSelector(step.action)) ? target : target?.querySelector(demoSelector(step.action)));
  if (action) {
    action.classList.add("demo-action");
    action.tabIndex = 0;
    if (action.tagName === "A") action.setAttribute("role", "button");
  }
  return {target, action};
}
