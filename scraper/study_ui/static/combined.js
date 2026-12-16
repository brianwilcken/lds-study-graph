"use strict";

// Contributor links carry local IDs. A merged ID is never a starting point
// for retrieval, which always uses the chosen branch's own saved graph.
let contributionJump;

function graphViews(session, tree, numbers) {
  const toggle = byId("graph-scope");
  const version = historyRequest;
  const heading = byId("saved-graph-heading");
  const title = heading.textContent;
  const message = byId("graph-message");
  toggle.value = "branch";
  toggle.hidden = Boolean(session.pruned_by) || !(tree.branches.length || tree.recycle_bin.length);
  toggle.disabled = false;
  showError("graph-message");
  function branch() {
    heading.textContent = title;
    renderSavedConnections(session.result, numbers, session);
  }
  toggle.onchange = async () => {
    showError("graph-message");
    if (toggle.value === "branch") return branch();
    toggle.disabled = true;
    message.textContent = "Combining saved connections…";
    message.hidden = false;
    try {
      const graph = await request("/api/research/" + session.session_id + "/graph");
      if (historyRequest !== version) return;
      heading.textContent = "Combined connections";
      showError("graph-message");
      renderCombined(session, graph, tree);
    } catch (error) {
      if (historyRequest !== version) return;
      toggle.value = "branch";
      branch();
      showError("graph-message", error.message);
    } finally {
      if (historyRequest === version) toggle.disabled = false;
    }
  };
  branch();
  const target = contributionJump;
  contributionJump = null;
  if (!target || target.hash !== location.hash) return;
  if (target.passage) {
    const card = byId("saved-passage-" + target.id);
    card?.focus();
    card?.scrollIntoView({ block: "start" });
  } else {
    const dropdown = byId("saved-selection");
    dropdown.value = target.id;
    if (dropdown.value) dropdown.onchange();
    dropdown.focus();
    heading.scrollIntoView({ block: "start" });
  }
}

function renderCombined(session, graph, tree) {
  const selection = byId("saved-selection");
  const support = byId("saved-support");
  const items = new Map([...graph.nodes, ...graph.edges].map(item => [item.id, item]));
  const passages = new Map(graph.passages.map(p => [p.id, p]));
  const branches = new Map(tree.branches.map((b, i) => [b.branch_id, { ...b, number: i + 1 }]));
  const size = items.size + passages.size;
  byId("saved-inspector").hidden = !size;
  byId("saved-jump").hidden = false;
  byId("saved-graph-count").textContent =
    graph.nodes.length + " nodes · " + graph.edges.length + " relationships · " + passages.size + " passages";
  selection.replaceChildren();
  support.replaceChildren();
  for (const item of items.values()) selection.append(new Option(labelFor(item, graph), item.id));
  for (const p of passages.values()) {
    const revision = p.revision ? " · " + p.revision.slice(0, 10) : "";
    selection.append(new Option("Passage · " + p.label + revision, "quote-" + p.id));
  }

  function contributors(item, passage) {
    for (const c of item.contributors) {
      const b = branches.get(c.branch_id);
      const label = b ? "Branch " + b.number + " · " + b.title + " · " + b.question : "Original Ask · " + tree.root.question;
      const link = element("a", label, "contributor-link");
      link.href = branchLink(session.session_id, c.branch_id);
      link.onclick = event => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        contributionJump = { hash: link.hash, id: c.item_id, passage };
        if (link.hash === location.hash) openEvidence(session.session_id);
        else location.hash = link.hash;
      };
      support.append(link);
      if (c.routes) {
        const routes = new Set(c.routes.map(r => {
          const label = r.route === "graph" ? "Graph hop " + r.hop
            : r.route === "corpus" ? "Selected sources" : r.route === "local" ? "Local search" : r.route;
          return r.rank ? label + " #" + r.rank : label;
        }));
        support.append(element("p", [...routes].join(" · ")));
      }
    }
  }

  function inspect(id) {
    selection.value = id;
    const isPassage = id.startsWith("quote-");
    const item = isPassage ? passages.get(id.slice(6)) : items.get(id);
    graphs.saved?.elements().unselect();
    graphs.saved?.getElementById(item.id).select();
    support.replaceChildren(element("h3", isPassage ? item.label : labelFor(item, graph)));
    if (isPassage) {
      if (item.revision) support.append(element("p", "Source revision · " + item.revision));
      const contributor = item.contributors.find(c => (c.branch_id || null) === (session.branch_id || null))
        || item.contributors[0];
      const owner = {session_id:session.session_id, contributor};
      support.append(selectable(element("blockquote", item.quote), owner,
        {kind:"passage", passage_id:contributor.item_id}));
    }
    support.append(element("strong", "Contributing branches"));
    contributors(item, isPassage);
    if (isPassage) return;
    const evidence = new Set(item.evidence || []);
    if (passages.has(item.id)) evidence.add(item.id);
    if (item.kind) {
      for (const edge of graph.edges) {
        if (edge.source === id || edge.target === id) edge.evidence.forEach(pid => evidence.add(pid));
      }
    }
    for (const pid of evidence) {
      const passage = passages.get(pid);
      const button = element("button", "View passage · " + passage.label, "button quiet compact");
      button.onclick = () => inspect("quote-" + pid);
      support.append(button);
    }
  }
  selection.onchange = () => inspect(selection.value);
  renderGraph("saved", graph, inspect);
  showGraphEmpty("saved", { graph });
  if (selection.value) inspect(selection.value);
}
