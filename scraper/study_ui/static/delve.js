"use strict";

function branchLink(sessionId, branchId) {
  return "#history/" + sessionId + (branchId ? "/branches/" + branchId : "");
}

function inheritedSettings(parent, parentQuestion, showRetrieval = false) {
  const settings = parent.settings;
  const names = (ids) => (ids || []).map(id => settings.import_titles?.[id] || collectionNames[id] || id);
  const documents = (docs) => Object.values(docs || {}).map(doc => doc.title);
  const sources = [...names(settings.collections), ...documents(settings.documents)];
  const graph = [...names(settings.graph_collections), ...documents(settings.graph_documents)];
  const fields = element("dl", "", "delve-settings");
  for (const [label, value] of [
    ["Original Ask", parent.original_question || parent.question],
    ["Parent question", parent.original_question && parentQuestion !== parent.original_question && parentQuestion],
    ["Search sources", sources.join(", ") || "None"],
    ["Graph", !settings.expand ? "Off" : settings.follow_other_sources ? "Across sources" : "Selected sources only"],
    ["Graph sources", settings.expand && settings.follow_other_sources && graph.join(", ")],
  ]) {
    if (value) fields.append(element("dt", label), element("dd", value));
  }
  if (showRetrieval) {
    const { preset, overrides, effective, defaults } = parent.retrieval;
    fields.append(element("dt", "Model"), element("dd", parent.model),
      element("dt", "Effort"), element("dd", preset));
    for (const [key, spec] of Object.entries(delveCatalog.controls)) {
      const note = key in overrides ? " · override (preset " + defaults[key] + ")" : "";
      fields.append(element("dt", spec.title), element("dd", effective[key] + note));
    }
  }
  return fields;
}

let delveCatalog;
let queuedDelve;

function retrievalControls(source, readerWindow) {
  const { presets, controls } = delveCatalog;
  const saved = source.retrieval;
  const effort = byId("delve-effort");
  const model = byId("delve-model");
  const grid = byId("delve-controls");
  const fields = {};
  const original = saved?.preset ?? source.settings.effort;
  const defaults = saved?.defaults ?? presets[original];
  const inherited = saved?.effective ?? { ...defaults, ...source.settings.overrides };
  const initial = { ...inherited };
  if (readerWindow !== undefined) initial.context_window = readerWindow;
  let reset = false;
  model.replaceChildren(...Array.from(byId("ask-model").options, opt => opt.cloneNode(true)));
  if (!Array.from(model.options).some(opt => opt.value === source.model)) {
    model.add(new Option(source.model, source.model));
  }
  grid.replaceChildren();
  for (const [key, spec] of Object.entries(controls)) {
    const label = element("label", spec.title);
    const input = element("input");
    input.id = "delve-" + key;
    input.type = "number";
    input.required = true;
    input.min = spec.minimum;
    input.max = spec.maximum;
    input.oninvalid = () => { byId("delve-advanced").open = true; };
    input.oninput = update;
    fields[key] = input;
    label.append(input, element("small"));
    grid.append(label);
  }

  function update() {
    const base = reset ? presets[effort.value] : defaults;
    let changes = 0;
    for (const [key, input] of Object.entries(fields)) {
      const changed = input.valueAsNumber !== base[key];
      changes += Number(changed);
      input.classList.toggle("custom", changed);
      input.nextElementSibling.textContent = input.min + "–" + input.max +
        (changed ? " · Override (preset " + base[key] + ")" : " · Preset");
    }
    byId("delve-custom").textContent = changes ? " · " + changes + (changes === 1 ? " override" : " overrides") : "";
  }

  function populate(usePreset) {
    reset = usePreset;
    if (!reset) {
      effort.value = original;
      model.value = source.model;
    }
    const values = reset ? presets[effort.value] : initial;
    for (const [key, input] of Object.entries(fields)) input.value = values[key];
    update();
  }
  effort.onchange = byId("delve-reset").onclick = () => populate(true);
  byId("delve-restore").onclick = () => populate(false);
  byId("delve-advanced").open = false;
  populate(false);
  byId("delve-options").hidden = false;
  return () => {
    const base = reset ? presets[effort.value] : inherited;
    const preview = {};
    const overrides = {};
    for (const [key, input] of Object.entries(fields)) {
      preview[key] = input.valueAsNumber;
      if (preview[key] !== base[key]) overrides[key] = preview[key];
    }
    return { preset: reset ? effort.value : undefined, model: model.value === source.model ? undefined : model.value,
      overrides, preview };
  };
}

function delveButton(sessionId, passage, edgeId, parent, readerWindow) {
  const button = element("button", "Delve", "button quiet compact delve-button");
  button.type = "button";
  button.onclick = () => openDelve(sessionId, parent, passage, edgeId, readerWindow());
  return button;
}

function graphDelveButton(sessionId, parent, graph, item) {
  if (!sessionId || parent?.pruned_by) return null;
  const entity = item.kind === "entity";
  if (!entity && !item.id.startsWith("relationship-")) return null;
  const button = element("button", entity ? "Delve from entity" : "Investigate relationship", "button primary compact graph-delve");
  button.type = "button";
  button.onclick = () => openDelve(sessionId, parent, {
    id: item.id, title: labelFor(item, graph), graphKind: entity ? "entity" : "relationship",
  });
  return button;
}

async function openDelve(sessionId, parent, passage, edgeId, readerWindow) {
  const editing = !passage;
  const kind = passage?.graphKind;
  const dialog = byId("delve-dialog");
  const save = byId("delve-save");
  const run = byId("delve-run");
  const counter = byId("delve-counterarguments");
  const form = byId("delve-form");
  const question = byId("delve-question");
  const path = "/api/research/" + sessionId;
  form.reset();
  run.hidden = editing;
  counter.checked = editing && parent.counterarguments;
  form.onsubmit = event => event.preventDefault();
  run.disabled = save.disabled = true;
  showError("delve-error");
  byId("delve-heading").textContent = editing ? "Edit retrieval settings" : "Start a Delve";
  byId("delve-follow-up").hidden = editing;
  byId("delve-options").hidden = true;
  byId("delve-title").textContent = editing ? parent.question : passage.title;
  const leads = byId("delve-leads");
  leads.hidden = true;
  leads.replaceChildren();
  byId("delve-quote").textContent = "";
  byId("delve-quote").hidden = editing || kind === "entity";
  byId("delve-inherited").textContent = "Loading the saved starting point…";
  byId("delve-note").textContent = editing
    ? "Changes apply to this pending branch and future children. Existing children keep their settings."
    : "Run Delve now for a cited answer, or save the branch to review its settings later.";
  save.textContent = editing ? "Save settings" : "Save branch";
  dialog.showModal();
  dialog.scrollTop = 0;
  if (!editing) question.focus({ preventScroll: true });
  const controller = new AbortController();
  dialog.addEventListener("close", () => controller.abort(), { once: true });
  try {
    // Ask can still be streaming. Preview the server's saved evidence.
    const source = parent || await request(path + "/evidence");
    if (controller.signal.aborted) return;
    if (passage?.highlight) {
      const h = passage.highlight;
      byId("delve-quote").textContent = h.text;
      if (["commentary", "finding"].includes(h.kind)) {
        let citations;
        if (h.kind === "finding") {
          const saved = passage.saved;
          citations = saved.output.findings[h.index].citations.map(n => saved.inputs.evidence.find(r => r.number === n)?.passage);
        } else {
          citations = source.commentary?.paragraphs[h.index]?.citations.map(id => source.result.passages.find(p => p.id === id));
        }
        if (!citations) throw new Error("Reopen this commentary in History and select the claim again.");
        showCitationLeads(leads, citations);
        leads.hidden = false;
        byId("delve-note").textContent = "Delve will search for the highlighted claim and review eligible citations alongside new matches. Only source passages can serve as evidence.";
      }
    } else if (kind) {
      const items = kind === "entity" ? source.result.graph.nodes : source.result.graph.edges;
      const target = items.find(item => item.id === passage.id);
      if (!target) throw new Error("Reopen the saved graph to select this item.");
      if (kind === "entity") {
        byId("delve-note").textContent = "Delve will search from excerpts the model selects for this entity and question.";
        byId("delve-title").textContent += " · " + target.type + " · " + target.id.slice(7, 17);
      } else {
        byId("delve-note").textContent = "Delve will compare this directed claim with its sources and related wording.";
        byId("delve-quote").textContent = target.evidence.map(id => {
          const p = source.result.passages.find(p => p.id === id);
          return p.title + " — " + (target.spans?.find(span => span.passage_id === id)?.text || p.quote);
        }).join("\n\n") || "No recorded support. This claim is an investigative lead.";
      }
    } else if (!editing) {
      const saved = source.result.passages.find(p => p.id === passage.id);
      const span = source.result.graph.edges.find(e => e.id === edgeId)?.spans?.find(s => s.passage_id === passage.id);
      if (!saved || saved.access_revoked || saved.source_deleted || (edgeId && !span)) {
        throw new Error("This excerpt is no longer available for a new branch.");
      }
      byId("delve-quote").textContent = edgeId ? span.text : saved.quote;
    }
    byId("delve-inherited").replaceChildren(inheritedSettings(source, editing ? source.parent_question : source.question));
    const choices = retrievalControls(source, readerWindow);
    run.disabled = save.disabled = false;
    form.onsubmit = async event => {
      event.preventDefault();
      if (save.disabled) return;
      run.disabled = save.disabled = true;
      try {
        const launch = event.submitter === run;
        const settings = { ...choices(), counterarguments: counter.checked };
        const result = editing
          ? await request(path + "/branches/" + source.branch_id + "/settings",
            { revision_id: source.revision_id, ...settings })
          : await request(path + "/branches", {
            highlight: passage.highlight, parent_id: source.branch_id, parent_revision_id: source.revision_id,
            entity_id: kind === "entity" ? passage.id : undefined, passage_id: kind ? undefined : passage.id,
            edge_id: kind === "relationship" ? passage.id : edgeId, follow_up: question.value.trim(), ...settings,
          });
        if (controller.signal.aborted) return;
        dialog.close();
        if (editing) await openEvidence(sessionId);
        else {
          queuedDelve = launch ? {revision: result.revision_id,
            notes: parent && notebookView?.session === parent ? chosenNotes() : []} : null;
          location.hash = branchLink(sessionId, result.branch_id);
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          showError("delve-error", error.message);
          run.disabled = save.disabled = false;
        }
      }
    };
  } catch (error) {
    if (!controller.signal.aborted) {
      byId("delve-inherited").replaceChildren();
      showError("delve-error", error.message);
    }
  }
}

const branchStatuses = {
  pending: "Retrieval pending", running: "In progress", complete: "Complete", stopped: "Stopped",
  partial: "Partial results", failed: "Search failed", interrupted: "Interrupted",
};

function searchButton(session, edit) {
  const path = "/api/research/" + session.session_id + "/branches/" + session.branch_id;
  const revision = { revision_id: session.revision_id };
  const hash = location.hash;
  const controls = element("div", "", "branch-actions");
  const run = element("button", "Run Delve", "button primary compact");
  const search = element("button", "Find passages only", "button quiet compact");
  const stop = element("button", "Stop", "button quiet compact");
  run.id = "delve-start";
  search.id = "delve-search";
  stop.id = "delve-stop";
  stop.hidden = true;
  const status = element("p", "", "dialog-note");
  status.setAttribute("role", "status");
  controls.append(run);
  if (!session.start.kind) controls.append(search);
  if (edit) controls.append(edit);
  controls.append(stop, status);
  const current = () => controls.isConnected && location.hash === hash;
  let busy = false;
  function pending(value) {
    busy = value;
    run.disabled = search.disabled = value;
    if (edit) edit.disabled = value;
    stop.hidden = true;
  }

  // A lost launch response is ambiguous. Check this revision without
  // submitting another investigation or replacing a different open page.
  async function monitor(uncertain = false) {
    if (!current() || !busy) return;
    try {
      const info = await request(path + "/progress");
      if (!current() || !busy) return;
      if (!info.running || info.revision_id !== revision.revision_id) {
        if (uncertain) {
          const latest = await request(path);
          if (!current() || !busy) return;
          if (latest.revision_id === revision.revision_id && latest.status === "pending") {
            pending(false);
            status.textContent = "The branch is saved, but the search didn’t start. Try again.";
            return;
          }
        }
        busy = false;
        return openEvidence(session.session_id);
      }
      stop.hidden = !info.can_stop;
      status.textContent = [
        info.phase, info.hop && "Hop " + info.hop,
        info.batches && info.completed + "/" + info.batches + " batches",
        Number.isInteger(info.workers) && info.workers > 0 && info.workers + " in progress",
      ].filter(Boolean).join(" · ");
      uncertain = false;
    } catch (error) {
      if (!current() || !busy) return;
      if (error.status && error.status < 500 && error.status !== 429) {
        status.textContent = error.message;
        return;
      }
      status.textContent = "Reconnecting to check this branch. You can also reopen it from History.";
    }
    if (current() && busy) setTimeout(() => monitor(uncertain), 1000);
  }

  async function start(full, notes) {
    if (busy) return;
    pending(true);
    status.textContent = full ? "Starting Delve…" : "Starting passage search…";
    const body = full ? { ...revision, prior_version: chosenPrior(), note_versions: notes ?? chosenNotes() } : revision;
    try {
      const result = await request(path + (full ? "/run" : "/search") + "?background=true", body);
      if (!current()) return;
      if (result.status === "running") return monitor();
      busy = false;
      return openEvidence(session.session_id);
    } catch (error) {
      if (!current()) return;
      if (!error.status || error.status >= 500) {
        status.textContent = "Checking whether the search started…";
        return monitor(true);
      }
      status.textContent = error.message;
      pending(false);
    }
  }
  run.onclick = () => start(true);
  search.onclick = () => start(false);
  stop.onclick = async () => {
    stop.disabled = true;
    try {
      await request(path + "/stop", revision);
      status.textContent = "Stopping and saving completed work…";
    } catch (error) {
      status.textContent = error.message;
      stop.disabled = false;
    }
  };
  if (session.status === "running") {
    pending(true);
    queueMicrotask(() => monitor());
  } else if (queuedDelve?.revision === session.revision_id) {
    const notes = queuedDelve.notes;
    queuedDelve = null;
    queueMicrotask(() => { if (current()) start(true, notes); });
  }
  return controls;
}

function assessment(item) {
  const labels = { omitted: "Model returned no score", candidate_limit: "Unscored · candidate limit",
    no_selected_support: "No qualifying support", deadline: "Unscored · time limit" };
  const reason = item.reason || (item.score && "No reason supplied");
  return [item.score && item.score + "/5", labels[item.decision] || item.decision.replaceAll("_", " "), reason]
    .filter(Boolean).join(" · ");
}

function renderReview(session, numbers) {
  const record = session.search;
  const body = byId("run-body");
  byId("run-record").querySelector("summary").textContent = "Delve review record";
  body.replaceChildren();
  const items = Object.values(record.decisions);
  body.append(element("p", record.model + " · " + items.filter(i => i.score).length +
    " scored · " + record.exploration_reason.replaceAll("_", " ")));
  for (const batch of record.batches) {
    const attempts = batch.attempts.length;
    body.append(element("p", "Hop " + batch.hop + " · " + batch.ids.length + " candidates · " +
      batch.outcome + (attempts > 1 ? " · " + attempts + " attempts" : "")));
  }
  const list = element("ol");
  for (const item of items.sort((a, b) => (b.score || 0) - (a.score || 0))) {
    const row = element("li");
    row.dataset.pid = item.id;
    if (item.relationship) row.append(element("strong", item.relationship.join(" → ") + " "));
    for (const pid of item.evidence || [item.id]) {
      const ref = record.decisions[pid].reference;
      row.append(ref ? element("span", ref.locator || ref.chunk_id) : savedCitation(pid, numbers.get(pid)));
    }
    row.append(element("span", " " + assessment(item)));
    list.append(row);
  }
  body.append(list);
}

function renderMatches(session, numbers) {
  const record = session.search;
  const list = byId("delve-matches");
  list.replaceChildren();
  byId("delve-results").hidden = !record || record.mode === "shared";
  if (record?.mode === "shared") return new Set();
  const matched = new Set();
  if (!record) return matched;
  const local = record.operations.find(op => op.route === "local");
  const names = { reference: "Scripture reference", local: local?.scope?.window_chunks ? "Nearby passages" : "Same section",
    citation: "Citation lead", corpus: "Selected sources", counterarguments: "Counterarguments", claim: "Claim", support: "Original wording" };
  const outcomes = record.operations.map(op => {
    const result = op.outcome === "complete" ? String(op.count) : op.outcome === "partial" ? op.count + " of " + op.scope.requested : op.outcome === "timeout" ? "timed out" : "unavailable";
    const via = numbers.has(op.via) ? " from passage " + numbers.get(op.via) : "";
    return names[op.route] + via + " · " + result + (op.scope?.omitted ? " (some sources unavailable)" : "");
  });
  if (record.notice) outcomes.push(record.notice);
  if (record.error && record.error !== "stopped") outcomes.push(record.error === "timeout" ? "Search preparation timed out." : "Search preparation failed.");
  if (record.status === "complete" && !record.matches.length) outcomes.push("No additional passages found.");
  if (record.mode === "delve") {
    if (record.seed_id) matched.add(record.seed_id);
    if (record.graph_error) outcomes.push("Graph " + record.graph_error);
    if (!record.context_available) outcomes.push("Surrounding text unavailable");
    if (record.exploration_reason === "deadline") outcomes.push("Review time limit reached");
    if (session.status === "stopped") outcomes.push("Stopped by user. Completed work saved.");
  } else if (record.matches.length) outcomes.push("Ranks show similarity within each search. Choose Delve on a passage for model review.");
  byId("delve-outcomes").textContent = outcomes.join("   /   ");
  const passages = new Map(session.result.passages.map(p => [p.id, p]));
  for (const match of record.matches) {
    const passage = passages.get(match.passage_id);
    if (!passage) continue;
    matched.add(passage.id);
    const card = passageCard(passage, numbers.get(passage.id), true, session.session_id, session);
    const paths = element("div", "", "match-routes");
    for (const hit of match.routes) {
      const label = hit.route === "graph"
        ? "Hop " + hit.hop + " · " + record.decisions[hit.edge_id].relationship.join(" → ")
        : names[hit.route] + (hit.rank ? " #" + hit.rank : "");
      const badge = element("span", label);
      if (numbers.has(hit.via)) {
        const via = element("button", "via passage " + numbers.get(hit.via), "button quiet compact");
        via.onclick = () => byId("saved-passage-" + hit.via)?.focus();
        badge.append(" ", citationTooltip(via, passages.get(hit.via)?.title));
      }
      paths.append(badge);
    }
    if (record.decisions) paths.append(element("p", assessment(record.decisions[passage.id])));
    card.querySelector(".passage-top").after(paths);
    list.append(card);
  }
  byId("delve-match-count").textContent = String(list.childElementCount);
  return matched;
}

function renderTree(session, tree) {
  const nav = byId("research-tree");
  nav.hidden = !tree.branches.length && !tree.recycle_bin.length;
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
    if (item.branch_id) link.append(element("small", branchStatuses[item.status]));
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
  if (session.branch_id && !session.pruned_by) {
    const remove = element("button", "Remove branch", "button quiet compact");
    remove.id = "prune-branch";
    remove.onclick = () => {
      if (window.confirm("Move this branch and all its descendants to the Recycle Bin? You can restore them later.")) {
        moveBranch(session, session, false, remove);
      }
    };
    nav.append(remove);
  }
  if (tree.recycle_bin.length) {
    const bin = element("details");
    bin.id = "recycle-bin";
    bin.open = Boolean(session.pruned_by);
    bin.append(element("summary", "Recycle Bin · " + tree.recycle_bin.length));
    const archived = new Set(tree.recycle_bin.map(item => item.branch_id));
    for (const item of tree.recycle_bin) {
      const row = element("div", "", "bin-row");
      const link = element("a", item.title + " · " + item.question);
      link.href = branchLink(session.session_id, item.branch_id);
      if (item.branch_id === session.branch_id) link.setAttribute("aria-current", "page");
      row.append(link);
      if (item.branch_id === item.pruned_by) {
        if (archived.has(item.parent_id)) row.append(element("small", "Restore parent first"));
        else {
          const restore = element("button", "Restore subtree", "button quiet compact");
          restore.onclick = () => moveBranch(session, item, true, restore);
          row.append(restore);
        }
        row.append(disposeButton(session, item));
      } else row.append(element("small", "Restored with parent"));
      bin.append(row);
    }
    nav.append(bin);
  }
}

async function moveBranch(session, item, restore, button) {
  button.disabled = true;
  const current = location.hash;
  const path = "/api/research/" + session.session_id + "/branches/" + item.branch_id;
  try {
    await request(path + (restore ? "/restore" : "/prune"), { revision_id: item.revision_id });
    if (location.hash !== current) return;
    const target = branchLink(session.session_id, restore ? item.branch_id : item.parent_id);
    if (current === target) await openEvidence(session.session_id);
    else location.hash = target;
  } catch (error) {
    button.disabled = false;
    showError("saved-message", error.message);
  }
}

function showCitationLeads(box, citations, saved = false) {
  box.append(element("strong", "Citation leads · " + citations.length));
  if (!citations.length) return;
  const list = element("ol");
  for (const p of citations) {
    const row = element("li");
    if (saved && p.passage_id) {
      const button = element("button", p.title, "button quiet compact");
      button.onclick = () => {
        const target = byId("saved-passage-" + p.passage_id);
        if (target) {
          target.focus();
          target.scrollIntoView({block:"center"});
        } else highlightMessage("This citation is unavailable.");
      };
      row.append(button);
    } else row.textContent = p?.title || "Unresolved citation";
    list.append(row);
  }
  box.append(list);
}

function renderBranch(session) {
  const card = byId("branch-start");
  const child = Boolean(session.branch_id);
  const full = session.search?.mode === "delve";
  card.hidden = !child;
  card.replaceChildren();
  byId("saved-answer-heading").textContent = full ? "Delve commentary" : child ? "Inherited commentary" : "Saved commentary";
  byId("saved-passages-heading").textContent = child ? "Inherited passages" : "Saved passages";
  byId("saved-graph-heading").textContent = full ? "Delve connections" : child ? "Inherited connections" : "Saved connections";
  byId("run-record").querySelector("summary").textContent = child ? "Inherited run record" : "Run record";
  if (!child) return;
  const start = session.start;
  const passage = session.result.passages.find(p => p.id === (session.search?.seed_id || start.passage_id));
  const back = element("a", "↑ Parent branch");
  back.href = branchLink(session.session_id, session.parent_id);
  card.append(back);
  if (session.pruned_by) card.append(element("p", "In the Recycle Bin · Read-only history", "notice"));
  if (session.search?.mode === "shared") {
    byId("saved-answer-heading").textContent = "Saved commentary";
    byId("saved-passages-heading").textContent = "Saved passages";
    byId("saved-graph-heading").textContent = "Saved connections";
    card.append(element("h2", "Shared selection"), element("p", "Research by " + session.credit.authors.join(", ") +
      " · source version " + session.credit.source_version.slice(0, 8)));
    return;
  }
  if (start.kind === "commentary") {
    card.append(element("h2", "Highlighted claim"), element("blockquote", start.quote),
      element("p", "This claim guides the search. Only source passages count as evidence.", "dialog-note"));
    showCitationLeads(card, start.citations, true);
  } else if (start.kind) {
    card.append(element("h2", start.kind === "entity" ? "Starting entity" : "Claim under investigation"),
      element("p", start.title));
    if (start.entity) {
      card.append(element("p", start.entity.type + " · " + start.entity.id.slice(7, 17), "count"));
    } else {
      for (const support of start.supports) {
        const p = session.result.passages.find(row => row.id === support.passage_id);
        card.append(element("p", support.title, "count"),
          selectablePassage(element("blockquote", support.quote), session, p, support.edge_id));
      }
      if (!start.supports.length) card.append(element("p", "No recorded support. This claim is an investigative lead."));
    }
  } else {
    card.append(element("h2", "Starting excerpt"), element("p", start.title, "count"),
      selectablePassage(element("blockquote", start.quote), session, passage, full ? null : start.edge_id));
    if (full) {
      const quote = card.querySelector("blockquote");
      quote.id = "saved-passage-" + passage.id;
      quote.dataset.citationTitle = passage.title || start.title;
      quote.tabIndex = -1;
      card.append(element("p", (session.included.includes(passage.id) ? "Included" : "Excluded") +
        (session.search.decisions[passage.id] ? " · " + assessment(session.search.decisions[passage.id]) : " · Corrected edition"), "dialog-note"));
    }
    if (passage.source_deleted || passage.access_revoked) {
      card.append(element("p", passage.source_deleted ? "Original source no longer available" : "Access withdrawn"));
    } else {
      card.append(passageLocation(session.session_id, passage, full ? null : start.edge_id, session));
    }
  }
  let edit;
  if (session.status === "pending") {
    edit = element("button", "Edit retrieval settings", "button quiet compact");
    edit.id = "delve-edit";
    edit.onclick = () => openDelve(session.session_id, session);
  }
  const canStart = !full && ["pending", "failed", "interrupted"].includes(session.status)
    && !passage?.source_deleted && !passage?.access_revoked;
  if (!session.pruned_by && (session.status === "running" || canStart)) {
    card.append(searchButton(session, edit));
  }
  const info = element("details");
  info.append(element("summary", full ? "Branch settings" : "Branch settings and inherited evidence"),
    inheritedSettings(session, session.parent_question, true));
  const fields = info.querySelector("dl");
  for (const [label, value] of [
    ["Parent revision", session.parent_revision_id], ["Included passages", String(session.included.length)],
    ["Counterargument search", session.counterarguments ? "Requested" : "Off"],
    ["Inherited exclusions", String(session.excluded.length)], ["Commentary version", session.commentary_ref || "None"],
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
