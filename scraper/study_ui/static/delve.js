"use strict";

function branchLink(sessionId, branchId) {
  return "#history/" + sessionId + (branchId ? "/branches/" + branchId : "");
}

function inheritedSettings(parent, parentQuestion, showRetrieval = false) {
  const settings = parent.settings;
  const names = (ids) => (ids || []).map(id => collectionNames[id] || id);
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

async function openDelve(sessionId, parent, passage, edgeId, readerWindow) {
  const editing = !passage;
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
  byId("delve-quote").textContent = "";
  byId("delve-quote").hidden = editing;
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
    if (!editing) {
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
            parent_id: source.branch_id, parent_revision_id: source.revision_id, passage_id: passage.id,
            edge_id: edgeId, follow_up: question.value.trim(), ...settings,
          });
        if (controller.signal.aborted) return;
        dialog.close();
        if (editing) await openEvidence(sessionId);
        else {
          queuedDelve = launch ? result.revision_id : null;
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
  controls.append(run, search);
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

  async function monitor(reopened) {
    if (!current() || !busy) return;
    try {
      const info = await request(path + "/progress");
      if (!current() || !busy) return;
      if (info.running) {
        stop.hidden = false;
        status.textContent = [
          info.phase, info.hop && "Hop " + info.hop,
          info.batches && info.completed + "/" + info.batches + " batches",
          info.workers && info.workers + " workers",
        ].filter(Boolean).join(" · ");
      } else if (reopened) {
        const latest = await request(path);
        if (current() && latest.status !== "running") return openEvidence(session.session_id);
      }
    } catch (error) {
      status.textContent = error.message;
    }
    if (current() && busy) setTimeout(() => monitor(reopened), 900);
  }

  async function start(full) {
    pending(true);
    status.textContent = "Searching the original section and selected sources…";
    try {
      if (full) setTimeout(() => monitor(false), 250);
      await request(path + (full ? "/run" : "/search"), revision);
      busy = false;
      if (current()) await openEvidence(session.session_id);
    } catch (error) {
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
    queueMicrotask(() => monitor(true));
  } else if (queuedDelve === session.revision_id) {
    queuedDelve = null;
    queueMicrotask(() => { if (current()) run.click(); });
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
    const workers = batch.attempts.map(a => a.worker).join(", ");
    body.append(element("p", "Hop " + batch.hop + " · " + batch.ids.length + " candidates · " +
      batch.outcome + (workers ? " · " + workers : "")));
  }
  const list = element("ol");
  for (const item of items.sort((a, b) => (b.score || 0) - (a.score || 0))) {
    const row = element("li");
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
  byId("delve-results").hidden = !record;
  const matched = new Set();
  if (!record) return matched;
  const local = record.operations.find(op => op.route === "local");
  const names = { local: local?.scope?.window_chunks ? "Nearby passages" : "Same section",
    corpus: "Selected sources", counterarguments: "Counterarguments" };
  const outcomes = record.operations.map(op => {
    const result = op.outcome === "complete" ? String(op.count) : op.outcome === "timeout" ? "timed out" : "unavailable";
    return names[op.route] + " · " + result + (op.scope?.omitted ? " (some sources unavailable)" : "");
  });
  if (record.error && record.error !== "stopped") outcomes.push(record.error === "timeout" ? "Search preparation timed out." : "Search preparation failed.");
  if (record.status === "complete" && !record.matches.length) outcomes.push("No additional passages found.");
  if (record.mode === "delve") {
    matched.add(record.seed_id);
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
        : names[hit.route] + " #" + hit.rank;
      paths.append(element("span", label));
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
  card.append(back, element("h2", "Starting excerpt"), element("p", start.title, "count"),
    element("blockquote", start.quote));
  if (full) {
    const quote = card.querySelector("blockquote");
    quote.id = "saved-passage-" + passage.id;
    quote.tabIndex = -1;
    card.append(element("p", "Always included · " + assessment(session.search.decisions[passage.id]), "dialog-note"));
  }
  if (passage.source_deleted || passage.access_revoked) {
    card.append(element("p", passage.source_deleted ? "Original source no longer available" : "Access withdrawn"));
  } else {
    card.append(passageLocation(session.session_id, passage, full ? null : start.edge_id, session));
  }
  let edit;
  if (session.status === "pending") {
    edit = element("button", "Edit retrieval settings", "button quiet compact");
    edit.id = "delve-edit";
    edit.onclick = () => openDelve(session.session_id, session);
  }
  const canStart = !full && ["pending", "failed", "interrupted"].includes(session.status)
    && !passage.source_deleted && !passage.access_revoked;
  if (session.status === "running" || canStart) {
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
