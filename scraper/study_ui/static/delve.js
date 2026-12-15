"use strict";

function branchLink(sessionId, branchId) {
  return "#history/" + sessionId + (branchId ? "/branches/" + branchId : "");
}

function inheritedSettings(parent, windowSize, parentQuestion = parent.question) {
  const settings = parent.settings;
  const names = (ids) => (ids || []).map(id => collectionNames[id] || id);
  const documents = (docs) => Object.values(docs || {}).map(doc => doc.title);
  const sources = [...names(settings.collections), ...documents(settings.documents)];
  const graph = [...names(settings.graph_collections), ...documents(settings.graph_documents)];
  const fields = element("dl", "", "delve-settings");
  for (const [label, value] of [
    ["Original Ask", parent.original_question || parent.question],
    ["Parent question", parent.original_question && parentQuestion !== parent.original_question && parentQuestion],
    ["Model", parent.model], ["Effort", settings.effort],
    ["Search sources", sources.join(", ") || "None"],
    ["Graph", !settings.expand ? "Off" : settings.follow_other_sources ? "Across sources" : "Selected sources only"],
    ["Graph sources", settings.expand && settings.follow_other_sources && graph.join(", ")],
    ["Context", windowSize + " on each side"],
  ]) {
    if (value) fields.append(element("dt", label), element("dd", value));
  }
  return fields;
}

function delveButton(sessionId, passage, edgeId, parent, count) {
  const button = element("button", "Delve", "button quiet compact delve-button");
  button.type = "button";
  button.addEventListener("click", async () => {
    const dialog = byId("delve-dialog");
    const save = byId("delve-save");
    const form = byId("delve-form");
    const question = byId("delve-question");
    const windowSize = Number(count.value);
    form.reset();
    save.disabled = true;
    showError("delve-error");
    byId("delve-title").textContent = passage.title;
    byId("delve-quote").textContent = "";
    byId("delve-inherited").textContent = "Loading the saved starting point…";
    dialog.showModal();
    question.focus();
    const controller = new AbortController();
    dialog.addEventListener("close", () => controller.abort(), { once: true });
    try {
      // Ask can still be streaming. Preview the server's saved evidence.
      const source = parent || await request("/api/research/" + sessionId + "/evidence");
      if (controller.signal.aborted) return;
      const saved = source.result.passages.find(p => p.id === passage.id);
      const span = source.result.graph.edges.find(e => e.id === edgeId)?.spans?.find(s => s.passage_id === passage.id);
      if (!saved || saved.access_revoked || saved.source_deleted || (edgeId && !span)) {
        throw new Error("This excerpt is no longer available for a new branch.");
      }
      byId("delve-quote").textContent = edgeId ? span.text : saved.quote;
      byId("delve-inherited").replaceChildren(inheritedSettings(source, windowSize));
      save.disabled = false;
      form.onsubmit = async (event) => {
        event.preventDefault();
        if (save.disabled) return;
        save.disabled = true;
        try {
          const child = await request("/api/research/" + sessionId + "/branches", {
            parent_id: source.branch_id, parent_revision_id: source.revision_id, passage_id: passage.id,
            edge_id: edgeId, window: windowSize, follow_up: question.value.trim(),
          });
          if (controller.signal.aborted) return;
          dialog.close();
          location.hash = branchLink(sessionId, child.branch_id);
        } catch (error) {
          if (!controller.signal.aborted) {
            showError("delve-error", error.message);
            save.disabled = false;
          }
        }
      };
    } catch (error) {
      if (!controller.signal.aborted) {
        byId("delve-inherited").replaceChildren();
        showError("delve-error", error.message);
      }
    }
  });
  return button;
}

function renderTree(session, tree) {
  const nav = byId("research-tree");
  nav.hidden = !tree.branches.length;
  nav.replaceChildren();
  if (nav.hidden) return;
  const list = element("ol");
  const children = new Map();
  for (const item of [tree.root, ...tree.branches]) {
    const li = element("li");
    const link = element("a");
    link.href = branchLink(session.session_id, item.branch_id);
    if (item.branch_id === session.branch_id) link.setAttribute("aria-current", "page");
    link.append(element("span", item.branch_id ? item.title : "Original Ask"), element("b", item.question));
    if (item.status === "pending") link.append(element("small", "Pending"));
    li.append(link);
    if (item.branch_id) {
      const parent = children.get(item.parent_id);
      if (!parent.list) {
        parent.list = element("ol");
        parent.li.append(parent.list);
      }
      parent.list.append(li);
    } else list.append(li);
    children.set(item.branch_id || null, { li });
  }
  nav.append(element("h2", "Research tree"), list);
}

function renderBranch(session) {
  const card = byId("branch-start");
  const child = Boolean(session.branch_id);
  card.hidden = !child;
  card.replaceChildren();
  byId("saved-answer-heading").textContent = child ? "Inherited commentary" : "Saved commentary";
  byId("saved-passages-heading").textContent = child ? "Inherited passages" : "Saved passages";
  byId("saved-graph-heading").textContent = child ? "Inherited connections" : "Saved connections";
  byId("run-record").querySelector("summary").textContent = child ? "Inherited run record" : "Run record";
  if (!child) return;
  const start = session.start;
  const passage = session.result.passages.find(p => p.id === start.passage_id);
  const back = element("a", "↑ Parent branch");
  back.href = branchLink(session.session_id, session.parent_id);
  card.append(back, element("h2", "Starting excerpt"), element("p", start.title, "count"),
    element("blockquote", start.quote));
  if (passage.source_deleted || passage.access_revoked) {
    card.append(element("p", passage.source_deleted ? "Original source no longer available" : "Access withdrawn"));
  } else {
    card.append(passageLocation(session.session_id, passage, start.edge_id, session));
  }
  const info = element("details");
  info.append(element("summary", "Inherited evidence and settings"),
    inheritedSettings(session, session.context_window, session.parent_question));
  const fields = info.querySelector("dl");
  for (const [label, value] of [
    ["Parent revision", session.parent_revision_id], ["Included passages", String(session.included.length)],
    ["Excluded spans", String(session.excluded.length)], ["Commentary version", session.commentary_ref || "None"],
  ]) fields.append(element("dt", label), element("dd", value));
  if (session.excluded.length) {
    const list = element("ul");
    for (const item of session.excluded) {
      list.append(element("li", (item.evidence.locator || item.evidence.passage_id) + " · " + item.decision.replaceAll("_", " ")));
    }
    info.append(list);
  }
  card.append(info);
}
