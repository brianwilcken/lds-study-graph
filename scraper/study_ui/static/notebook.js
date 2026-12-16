"use strict";

// Each view owns its draft, selections and polling lifetime. Nothing private is
// written to browser storage or carried to another branch on navigation.
let notebookView;

function chosenNotes() {
  const selected = [...document.querySelectorAll("#notebook .supply-note:checked")];
  for (const check of selected) check.checked = false;
  if (notebookView?.data) notebookView.countNotes();
  return selected.map(check => check.value);
}

function bookAction(label, action, primary = false) {
  return reviewButton(label, async () => {
    if (demonstration) return;
    const view = notebookView;
    try {
      await action(view);
    } catch (error) {
      if (view !== notebookView) return;
      view.message.textContent = error.message;
      view.message.scrollIntoView({block: "center"});
    }
  }, primary);
}

function disposeButton(session, item) {
  const button = bookAction("Delete permanently", async () => {
    const url = "/api/research/" + session.session_id + "/notebook/delete";
    const target = {branch_id: item.branch_id, revision_id: item.revision_id};
    const preview = await request(url + "-preview", target);
    if (!button.isConnected || !window.confirm("Permanently delete " + preview.branches.length +
      " branch(es), including their notes, questions and commentary? This cannot be undone. " +
      "Session pins and saved synthesis evidence will remain.\n\n" +
      preview.branches.map(b => b.question + " · " + b.branch_id.slice(0, 8)).join("\n"))) return;
    await request(url, {...target, confirmation: preview.confirmation});
    if (preview.branches.some(b => b.branch_id === session.branch_id)) location.hash = branchLink(session.session_id);
    else await openEvidence(session.session_id);
  });
  button.classList.add("book-delete");
  return button;
}

function noteButton(session, kind, id, label) {
  return bookAction(kind === "branch" ? "Add branch note" : "Add note", async view => {
    await view.ready;
    if (!view.current()) return;
    view.show("notes");
    const target = {branch_id: session.branch_id, revision_id: session.revision_id, kind, item_id: id};
    editNote(view, label, target);
  });
}

function passageTools(card, session, passage) {
  const tools = element("div", "", "book-tools");
  if (passage.source?.chunk_id && !passage.source_deleted && !passage.access_revoked) {
    const button = bookAction("Pin passage", async view => {
      await view.ready;
      if (!view.current()) return;
      const pin = view.data.local_pins[passage.id];
      if (pin) await removePin(view, pin);
      else {
        await request(view.url + "/notebook/pin", {branch_id: session.branch_id,
          revision_id: session.revision_id, passage_id: passage.id});
        await view.refresh();
      }
    });
    button.dataset.pinPassage = passage.id;
    if (notebookView?.data?.local_pins[passage.id] && notebookView.session === session) {
      button.textContent = "Unpin";
      button.setAttribute("aria-pressed", "true");
    }
    tools.append(button);
  }
  tools.append(noteButton(session, "passage", passage.id, passage.title));
  card.append(tools);
}

async function removePin(view, pin) {
  await request(view.url + "/notebook/unpin", {pin_id: pin});
  await view.refresh();
}

function editNote(view, label, target, previous) {
  const form = view.editor;
  form.className = "note-editor";
  const draft = element("textarea");
  draft.rows = 4;
  draft.readOnly = demonstration;
  draft.maxLength = 20000;
  draft.value = previous?.text || "";
  draft.setAttribute("aria-label", "Private note");
  const save = bookAction("Save note", async () => {
    if (!draft.value.trim()) return draft.focus();
    await request(view.url + "/notebook/note", {target, previous_id: previous?.version_id, text: draft.value});
    form.replaceChildren();
    await view.refresh();
    view.message.textContent = "Private note saved.";
  }, true);
  form.replaceChildren(element("strong", "Private note · " + label), draft, save,
    bookAction("Cancel", () => form.replaceChildren()));
  draft.focus();
}

function renderNotes(view) {
  const {session, data, notes} = view;
  const selected = new Set([...notes.querySelectorAll(".supply-note:checked")].map(c => c.value));
  notes.replaceChildren(element("p", "Private to you. Select a version to supply it as researcher writing for the next " +
    "Delve, revision or re-exploration here. The choice clears after use or navigation. Syntheses use evidence only."));
  if (!session.pruned_by) notes.append(noteButton(session, "branch", undefined, session.question));
  notes.append(view.editor);
  for (const note of data.notes) {
    const t = note.target;
    const item = reviewSection(notes, t.kind + " · " + t.label + " · " + note.versions[0].text.slice(0, 65));
    const link = element("a", t.branch_id ? "Open branch" : "Original Ask");
    link.href = branchLink(session.session_id, t.branch_id);
    item.append(link, element("p", [note.author, t.item_id, "Target version " + t.revision_id].filter(Boolean).join(" · "),
      "passage-meta"), bookAction("Edit note", () => editNote(view, t.label, undefined, note.versions[0])));
    if (t.highlight) item.append(element("blockquote", t.highlight.text));
    for (const version of note.versions) {
      const row = reviewCheck("Supply this version once · " + new Date(version.created).toLocaleString() +
        " · " + version.version_id.slice(0, 8), selected.has(version.version_id));
      const check = row.firstChild;
      check.className = "supply-note";
      check.value = version.version_id;
      check.onchange = () => {
        for (const other of item.querySelectorAll("input")) if (other !== check) other.checked = false;
        view.countNotes();
      };
      item.append(element("p", version.text, "book-text"), row);
    }
  }
  view.countNotes();
}

function renderPaths(box, paths, sid) {
  for (const path of paths) {
    const date = new Date(path.discovered_at).toLocaleString();
    if (path.deleted) {
      box.append(element("p", "Deleted branch " + path.branch_id + " · " + date, "passage-meta"));
      continue;
    }
    const trail = ["Original Ask", ...path.trail.map(id => id.slice(0, 8))].join(" → ");
    const steps = path.routes.map(r => [r.route, r.hop && "hop " + r.hop, r.via && "via " + r.via,
      r.edge_id].filter(Boolean).join(" ")).join(", ");
    const line = element("p", "", "passage-meta");
    const label = element(sid ? "a" : "span", trail);
    if (sid) label.href = branchLink(sid, path.branch_id);
    line.append(label, (path.pruned ? " · Pruned" : "") + " · " + date + " · " + steps +
      " · version " + path.revision_id.slice(0, 8) + (path.pin_only ? " · pin only" : ""));
    box.append(line);
  }
}

function renderPins(view) {
  const {pins, data} = view;
  pins.replaceChildren(element("p", data.pins.length ?
    "Included by default in every synthesis, even when a branch excludes the passage or moves to the Recycle Bin." :
    "Choose Pin passage on a saved quotation to keep it here across branches."));
  for (const entry of data.pins) {
    const box = wording(entry.passage);
    if (entry.available) {
      selectable(box.querySelector("blockquote"), view.session, {kind:"pin", pin_id:entry.pin_id});
      box.append(sourceLink(entry.passage));
    }
    else box.append(element("strong", "Saved quotation only · unavailable for new model use"));
    const paths = element("div", "", "pin-paths");
    renderPaths(paths, entry.paths, view.session.session_id);
    box.append(paths);
    box.append(bookAction("Unpin", () => removePin(view, entry.pin_id)));
    pins.append(box);
  }
  for (const button of document.querySelectorAll("[data-pin-passage]")) {
    const pinned = Boolean(data.local_pins[button.dataset.pinPassage]);
    button.textContent = pinned ? "Unpin" : "Pin passage";
    button.setAttribute("aria-pressed", String(pinned));
  }
}

function renderEvidence(box, inputs, owner, synthesisId) {
  const refs = new Map();
  const count = inputs.evidence.length;
  box.append(element("h3", "Evidence · " + count + (count === 1 ? " distinct passage" : " distinct passages")));
  for (const [index, s] of inputs.selections.entries()) {
    box.append(element("p", (index + 1) + ". " + (s.branch_id ? "Branch " + s.branch_id.slice(0, 8) : "Original Ask") +
      " · version " + s.revision_id + (s.head !== s.revision_id ? " · earlier version" : ""), "passage-meta"));
  }
  for (const [index, row] of inputs.evidence.entries()) {
    const p = row.passage;
    const detail = reviewSection(box, "[" + row.number + "] " + p.title + (row.pin_id ? " · Pinned" : "") +
      " · " + row.paths.length + (row.paths.length === 1 ? " path" : " paths"));
    detail.dataset.evidence = row.number;
    const quote = wording(p);
    if (!p.access_revoked && !p.source_deleted) {
      selectable(quote.querySelector("blockquote"), owner, {kind:"evidence", index, synthesis_id:synthesisId});
    }
    detail.append(quote);
    if (p.url) detail.append(sourceLink(p));
    renderPaths(detail, row.paths);
    refs.set(row.number, {detail, title: p.title});
  }
  for (const pin of inputs.pins.filter(p => p.omitted)) {
    box.append(element("p", "Omitted for this run · " + pin.citation.locator + " · " + pin.citation.chunk_id));
  }
  for (const warning of [...inputs.unavailable, ...inputs.conflicts]) box.append(element("p", warning, "manual-status"));
  return refs;
}

function composeSynthesis(view, previous) {
  const {compose, data, session} = view;
  const old = previous?.inputs;
  const question = element("textarea");
  question.rows = 2;
  question.maxLength = 1200;
  question.value = old?.question || session.original_question || session.question;
  question.setAttribute("aria-label", "Synthesis question");
  const model = element("select");
  model.setAttribute("aria-label", "Synthesis model");
  model.replaceChildren(...Array.from(byId("ask-model").options, opt => opt.cloneNode(true)));
  model.value = old?.model || session.model;
  if (!model.value) model.selectedIndex = 0;
  const preview = element("div");
  const form = element("div");
  compose.replaceChildren(element("h3", old ? "Successor to " + previous.version_id.slice(0, 8) : "New synthesis"), form, preview);
  if (old) form.append(element("p", "Current versions of surviving branches are selected. Review any changes below."),
    bookAction("Start a separate synthesis", () => composeSynthesis(view)));
  const label = element("label", "Research question");
  question.id = "synthesis-question";
  label.htmlFor = question.id;
  form.append(label, question, element("h3", "Active branches"));
  const branches = [];
  for (const branch of data.branches) {
    if (!branch.branch_id && data.fork_container) continue;
    if (["pending", "running"].includes(branch.status)) continue;
    const bid = branch.branch_id || null;
    const selected = old ? old.selections.some(s => s.branch_id === bid) : bid === (session.branch_id || null);
    const row = element("div", "", "book-choice");
    const label = (bid ? branch.title + " · " + bid.slice(0, 8) : "Original Ask") + " · " + branch.question;
    const choice = reviewCheck(label, selected);
    const versions = element("select");
    versions.setAttribute("aria-label", "Version of " + label);
    for (const v of branch.versions) {
      versions.add(new Option([v.kind, v.version_id.slice(0, 8), new Date(v.created).toLocaleString(),
        v.detached && "Separate result"].filter(Boolean).join(" · "), v.version_id));
    }
    versions.value = branch.revision_id;
    row.dataset.branch = bid || "root";
    row.append(choice, versions);
    form.append(row);
    branches.push({bid, check: choice.firstChild, versions});
  }
  const checks = [];
  if (data.pins.length) form.append(element("h3", "Session pins"),
    element("p", "Clear a pin to omit that quotation from this run, including any selected branch copies."));
  for (const entry of data.pins) {
    const row = reviewCheck(entry.passage.title + " · " + entry.passage.quote.slice(0, 100) +
      (entry.available ? "" : " · unavailable"), true);
    row.dataset.pin = entry.pin_id;
    checks.push({id: entry.pin_id, check: row.firstChild});
    form.append(row);
  }
  const review = bookAction("Preview evidence", async () => {
    const body = {question: question.value.trim(), model: model.value, previous_id: previous?.version_id,
      selections: branches.filter(b => b.check.checked).map(b => ({branch_id: b.bid, revision_id: b.versions.value})),
      omit: checks.filter(p => !p.check.checked).map(p => p.id)};
    if (!body.question) return question.focus();
    preview.replaceChildren(element("p", "Checking sources…"));
    const plan = await request(view.url + "/synthesis/preview", body).catch(error => {
      preview.replaceChildren();
      throw error;
    });
    if (!view.current() || !preview.isConnected || !preview.childElementCount) return;
    showPreview(plan, body);
  }, true);
  function showPreview(plan, body) {
    preview.replaceChildren();
    renderEvidence(preview, plan);
    const confirm = reviewCheck("I have reviewed these conflicts and want to use the displayed versions.");
    if (plan.conflicts.length) preview.append(confirm);
    if (!plan.unavailable.length) {
      const generate = bookAction("Generate synthesis", async () => {
        const saved = await request(view.url + "/synthesis/generate?background=true", {...body,
          fingerprint: plan.fingerprint, acknowledge_conflicts: confirm.firstChild.checked});
        if (!view.current()) return;
        composeSynthesis(view);
        view.show("history");
        await showHistory(view, saved.version_id);
      }, true);
      generate.disabled = Boolean(plan.conflicts.length);
      confirm.firstChild.onchange = () => { generate.disabled = !confirm.firstChild.checked; };
      preview.append(generate);
    }
    if (checks.length) preview.append(bookAction("Reset pin choices", () => {
      for (const pin of checks) pin.check.checked = true;
      preview.replaceChildren();
      review.focus();
    }));
    preview.scrollIntoView({block: "nearest"});
  }
  preview.className = "synthesis-preview";
  form.oninput = () => preview.replaceChildren();
  form.append(element("div", "", "book-tools"));
  form.lastChild.append(model, review);
  return {branches, checks, question, showPreview};
}

function showFindings(box, findings, refs, owner, synthesisId) {
  for (const [index, f] of findings.entries()) {
    const line = element("p", f.text + " ", "book-finding");
    selectable(line, owner, {kind:"finding", index, synthesis_id:synthesisId}, f.text);
    box.append(element("strong", f.kind[0].toUpperCase() + f.kind.slice(1)), line);
    for (const n of f.citations) {
      const ref = refs.get(n);
      if (!ref) continue;
      const {detail, title} = ref;
      const button = bookAction("[" + n + "]", () => {
        detail.open = true;
        detail.firstChild.focus();
        detail.scrollIntoView({block: "center"});
      });
      line.append(citationTooltip(button, title));
    }
  }
}

function renderSynthesis(view, box, saved) {
  const {inputs, output, status} = saved;
  box.replaceChildren(element("h3", inputs.question), element("p",
    [status, saved.model, new Date(saved.created).toLocaleString(), saved.version_id].join(" · "), "passage-meta"));
  if (!demonstration && ["complete", "partial"].includes(status)) {
    const panel = element("section", "", "peer authority");
    box.append(panel);
    authorityPanel(panel, view.session, saved);
  }
  if (inputs.credit) box.append(element("p", "Research by " + inputs.credit.authors.join(", ")));
  if (saved.changes.length) {
    box.append(element("strong", "Review changes"));
    for (const flag of saved.changes) box.append(element("p", flag, "manual-status"));
  }
  if (status !== "complete") box.append(element("p", status === "running" ?
    "Generating findings. You can leave and reopen this version later." :
    "Incomplete synthesis. Review the batch record and outstanding pins.", "manual-status"));
  if (output.error) box.append(element("p", output.error, "manual-status"));
  for (const b of output.batches.filter(b => b.status === "inconsistent")) {
    box.append(element("p", "Batch " + b.batch + " · " + b.error, "manual-status"));
  }
  const evidence = element("div");
  const owner = ["complete", "partial"].includes(status) && view.session;
  const refs = renderEvidence(evidence, inputs, owner, saved.version_id);
  showFindings(box, output.findings, refs, owner, saved.version_id);
  const decisions = element("div", "", "pin-review");
  if (output.pins.length) {
    decisions.append(element("h3", "Pin review"));
    box.append(decisions);
  }
  for (const pin of output.pins) {
    const label = pin.number ? "[" + pin.number + "]" : inputs.pins.find(p => p.pin_id === pin.pin_id).citation.locator;
    decisions.append(element("strong", label + " · " + pin.status));
    for (const d of pin.reviews) decisions.append(element("p", "Batch " + d.batch + " · " + d.disposition + " · " + d.reason));
  }
  const log = reviewSection(box, "Batch record · " + output.batches.length + (output.context ? " · " + output.context + " tokens" : ""));
  log.className = "batch-record";
  for (const b of output.batches) {
    log.append(element("h3", b.batch + " · " + b.stage + " · " + b.status), element("p", b.spans ?
      b.spans.map(s => "[" + s.number + "] characters " + s.start + "–" + s.end).join(", ") :
      "From batches " + b.from_batches.join(", ")));
    if (b.error) log.append(element("p", b.error));
    showFindings(log, b.findings || [], refs);
  }
  box.append(evidence);
  if (status !== "running") box.append(bookAction("Prepare successor", async () => {
    await view.refresh();
    composeSynthesis(view, saved);
    view.show("compose");
    view.compose.scrollIntoView({block: "start"});
  }));
}

async function showHistory(view, chosen, compare, examples) {
  const {history} = view;
  const sequence = ++view.sequence;
  const list = examples ?? await request(view.url + "/synthesis");
  if (!view.current() || sequence !== view.sequence) return;
  view.labels.history.textContent = "Saved syntheses · " + list.length +
    (list.some(s => s.changes.length) ? " · Review changes" : "");
  history.replaceChildren();
  if (!list.length) return history.append(element("p", "Generated versions will appear here."));
  const first = element("select"), second = element("select");
  first.setAttribute("aria-label", "Saved synthesis");
  second.setAttribute("aria-label", "Compare synthesis");
  second.add(new Option("Compare with another version…", ""));
  for (const s of list) {
    const label = [s.changes.length && "Review", s.version_id.slice(0, 8), s.status, s.question,
      new Date(s.created).toLocaleString()].filter(Boolean).join(" · ");
    first.add(new Option(label, s.version_id));
    second.add(new Option(label, s.version_id));
  }
  first.value = chosen || list[0].version_id;
  second.value = compare || "";
  if (!examples) {
    first.onchange = second.onchange = () => showHistory(view, first.value, second.value).catch(view.error);
  }
  const columns = element("div", "", "book-compare");
  const controls = element("div", "", "book-compare");
  controls.append(first, second);
  history.append(controls, columns);
  let running = false;
  for (const id of new Set([first.value, second.value].filter(Boolean))) {
    const saved = examples ? examples.find(v => v.version_id === id) : await request(view.url + "/synthesis?version_id=" + id);
    if (!view.current() || sequence !== view.sequence) return;
    const box = element("article");
    columns.append(box);
    renderSynthesis(view, box, saved);
    if (saved.previous_id && !second.value) {
      columns.before(bookAction("Compare with predecessor", () => showHistory(view, id, saved.previous_id)));
    }
    running ||= saved.status === "running";
  }
  if (running) setTimeout(() => {
    if (view.current() && sequence === view.sequence && !history.hidden) first.onchange();
  }, 2000);
}

function notebookPanel(session, current) {
  const panel = byId("notebook");
  const header = element("div", "", "book-tools");
  const message = element("p", "", "dialog-note");
  message.setAttribute("role", "status");
  const view = notebookView = {session, message, labels: {}, editor: element("div"), sequence: 0,
    current: () => current === historyRequest, url: "/api/research/" + session.session_id};
  view.error = e => { if (view.current()) message.textContent = e.message; };
  panel.hidden = false;
  panel.replaceChildren(header, message);
  const names = {notes: "Private notes", pins: "Pinned evidence", compose: "Synthesize findings", history: "Saved syntheses"};
  view.show = key => {
    for (const id of Object.keys(names)) {
      view[id].hidden = key !== id;
      view.labels[id].setAttribute("aria-expanded", String(key === id));
    }
    message.textContent = "";
  };
  for (const [id, label] of Object.entries(names)) {
    const area = view[id] = element("div", "", "book-body");
    area.id = "book-" + id;
    area.hidden = true;
    const button = view.labels[id] = bookAction(label, async () => {
      await view.ready;
      if (!view.current()) return;
      view.show(area.hidden ? id : null);
      if (id === "history" && !area.hidden) await showHistory(view);
    });
    button.setAttribute("aria-controls", area.id);
    button.setAttribute("aria-expanded", "false");
    header.append(button);
    panel.append(area);
  }
  view.countNotes = () => {
    const count = panel.querySelectorAll(".supply-note:checked").length;
    view.labels.notes.textContent = "Private notes · " + view.data.notes.length +
      (count ? " · " + count + " selected for commentary" : "");
  };
  view.populate = book => {
    view.data = book;
    view.labels.pins.textContent = "Pinned evidence · " + book.pins.length;
    renderNotes(view);
    renderPins(view);
    return composeSynthesis(view);
  };
  return view;
}

function openNotebook(session, current) {
  const view = notebookPanel(session, current);
  view.refresh = async () => {
    const book = await request(view.url + "/notebook" + (session.branch_id ? "?branch_id=" + session.branch_id : ""));
    if (view.current()) view.populate(book);
  };
  view.ready = view.refresh();
  view.ready.catch(view.error);
  request(view.url + "/synthesis").then(list => {
    if (view.current() && list.length && !view.sequence) view.labels.history.textContent += " · " + list.length +
      (list.some(s => s.changes.length) ? " · Review changes" : "");
  }).catch(view.error);
}
