"use strict";

function chosenPrior() {
  const check = document.querySelector("#revision-panel:not([hidden]) #include-prior:checked");
  if (check) {
    check.checked = false;
    return check.value;
  }
}

function reviewButton(text, action, primary = false) {
  const button = element("button", text, "button compact " + (primary ? "primary" : "quiet"));
  button.type = "button";
  button.onclick = async () => {
    button.disabled = true;
    try {
      await action();
    } catch (error) {
      const message = byId("review-message");
      if (message) {
        message.textContent = error.message;
        message.scrollIntoView({block: "center"});
      }
    } finally {
      button.disabled = false;
    }
  };
  return button;
}

function reviewSection(parent, title) {
  const section = element("details");
  section.append(element("summary", title));
  parent.append(section);
  return section;
}

function reviewCheck(label, checked = false) {
  const row = element("label");
  const check = element("input");
  check.type = "checkbox";
  check.checked = checked;
  row.append(check, " " + label);
  return row;
}

function versionPicker(versions, name) {
  const picker = element("select");
  picker.setAttribute("aria-label", name);
  for (const v of versions) {
    const label = [v.kind, v.details.model, new Date(v.created).toLocaleString(), v.version_id.slice(0, 8),
      v.detached && "Separate result"].filter(Boolean).join(" · ");
    picker.add(new Option(label, v.version_id));
  }
  return picker;
}

function wording(p) {
  const box = element("div", "", "review-quote");
  if (!p) return element("p", "Unavailable passage");
  const s = p.source || {};
  box.append(element("strong", p.title), element("p", [p.detail, s.reference, s.chunk_id, s.source_revision,
    Number.isInteger(s.start) && ("characters " + s.start + "–" + s.end)].filter(Boolean).join(" · "), "passage-meta"),
    element("blockquote", p.quote));
  return box;
}

function coverageList(items, passages, goto) {
  const list = element("ul", "", "coverage-list");
  for (const item of items || []) {
    const entry = element("li", (passages.get(item.passage_id)?.title || item.passage_id) + " · ");
    if (!item.links.length) entry.append(element("strong", "Unaddressed", "manual-status"));
    for (const link of item.links) {
      entry.append(reviewButton(link.treatment + " · ¶" + link.paragraph, () => goto(link.paragraph)));
    }
    list.append(entry);
  }
  return list;
}

function versionView(version, other, current) {
  const box = element("article", "", "version-view");
  const lookup = new Map(version.passages.map(p => [p.id, p]));
  const answer = version.commentary;
  const ids = answer.selection || version.included;
  box.append(element("h3", answer.question || version.question),
    element("p", [answer.model || "No commentary", version.revision_id.slice(0, 8),
      answer.prior && "Prior interpretation " + answer.prior.revision_id.slice(0, 8)].filter(Boolean).join(" · "), "count"));
  for (const note of answer.researcher_notes || []) {
    box.append(element("p", "Researcher note supplied · " + note.author + " · " + note.version_id, "passage-meta"));
  }
  if (current && JSON.stringify(current) !== JSON.stringify(ids)) {
    box.append(element("p", "Evidence or order differs from the current selection.", "manual-status"));
  }
  if (version.diff) {
    for (const [type, list] of Object.entries(version.diff)) {
      box.append(element("p", type + " · " + list.map(id => lookup.get(id)?.title || id).join(", ")));
    }
  }
  const compare = other && (other.commentary.selection || other.included);
  function versionQuote(pid) {
    const p = lookup.get(pid);
    const item = wording(p);
    if (p && !p.access_revoked && !p.source_deleted) selectable(item.querySelector("blockquote"), version.owner,
      {kind:"passage", passage_id:pid, historical:true});
    return item;
  }
  const evidence = reviewSection(box, "Evidence used · " + ids.length);
  for (const pid of ids) {
    const item = versionQuote(pid);
    if (compare && !compare.includes(pid)) item.prepend(element("strong", "Only in this selection", "manual-status"));
    evidence.append(item);
  }
  const paragraphs = [];
  box.append(coverageList(answer.coverage, lookup, n => paragraphs[n - 1]?.focus()));
  for (const item of answer.paragraphs || []) {
    const line = element("p", item.text);
    line.tabIndex = -1;
    selectable(line, version.owner, {kind:"commentary", index:paragraphs.length, historical:true}, item.text);
    paragraphs.push(line);
    const source = element("div");
    for (const id of item.citations) {
      const button = element("button", String(answer.evidence_ids.indexOf(id) + 1), "citation");
      button.onclick = () => source.replaceChildren(versionQuote(id));
      line.append(citationTooltip(button, lookup.get(id)?.title));
    }
    box.append(line, source);
  }
  return box;
}

function reviewSelection(panel, session, data, passages, path, query, save) {
  const selected = new Set(data.included);
  const area = reviewSection(panel, "Choose evidence · " + selected.size + " included");
  const included = element("div");
  area.append(included);
  const excluded = reviewSection(area, "Review excluded evidence");
  const boxes = new Map();
  const labels = { omitted: "Unselected without explanation", rejected: "Explicit rejection",
    below_threshold: "Below relevance threshold", candidate_limit: "Candidate cap", passage_limit: "Passage cap",
    branch_limit: "Branch cap", duplicate: "Duplicate", deadline: "Time limit before evaluation",
    timeout: "Timeout before evaluation", stopped: "Stopped before evaluation", unavailable: "Unavailable" };
  function decision(row) {
    return [labels[row.decision] || row.decision, row.model, row.score != null && row.score + "/5", row.reason]
      .filter(Boolean).join(" · ");
  }
  const ids = [...new Set([...selected, ...Object.keys(data.candidates)])];
  for (const pid of ids) {
    const row = data.candidates[pid] || {};
    const p = passages.get(pid);
    const card = element("div", "", "review-row");
    card.dataset.pid = pid;
    const title = row.unavailable ? "Unavailable candidate" : p?.title || row.reference?.locator || pid;
    const label = reviewCheck(title, selected.has(pid));
    const input = label.firstChild;
    boxes.set(pid, input);
    input.disabled = !p || (!selected.has(pid) && (p.source_deleted || p.access_revoked));
    card.append(label);
    if (Object.hasOwn(data.manual, pid)) card.append(element("strong",
      data.manual[pid] ? "Manually included" : "Manually excluded", "manual-status"));
    const routes = (row.routes || []).map(r => [r.route, r.hop && "hop " + r.hop, r.rank && "#" + r.rank,
      r.relationship?.join(" → ") || r.edge_id, r.via && "via " + (passages.get(r.via)?.title || r.via),
      r.decision && decision(r)].filter(Boolean).join(" · "));
    card.append(element("p", [p?.collection || row.reference?.collection, decision(row), ...routes].filter(Boolean).join(" / "), "passage-meta"));
    const detail = element("div");
    async function inspect(window) {
      const result = await request(path + "/inspect?" + query({passage_id: pid, revision_id: session.revision_id, window}));
      input.disabled = false;
      const quote = wording(result.passage);
      selectablePassage(quote.querySelector("blockquote"), session, result.passage);
      detail.replaceChildren(quote);
      if (result.context) {
        const c = result.context;
        const piece = row => selectable(element("blockquote", row.text), session,
          {kind:"context", passage_id:pid, window, chunk_id:row.chunk_id});
        const text = element("blockquote");
        const chars = Array.from(c.text);
        text.replaceChildren(chars.slice(0, c.start).join(""), element("mark", chars.slice(c.start, c.end).join("")),
          chars.slice(c.end).join(""));
        selectable(text, session, {kind:"context", passage_id:pid, window, chunk_id:c.source.chunk_id});
        detail.replaceChildren(...c.before.map(piece), text, ...c.after.map(piece));
      }
      if (!demonstration) passageTools(detail, session, result.passage);
    }
    if (!row.unavailable) {
      const inspectButton = reviewButton("Inspect", () => inspect(0));
      inspectButton.dataset.inspect = "";
      card.append(inspectButton, reviewButton("Context", () => inspect(2)));
    }
    if (selected.has(pid)) card.append(reviewButton("Move up", () => {
      if (card.previousElementSibling) included.insertBefore(card, card.previousElementSibling);
    }));
    card.append(detail);
    (selected.has(pid) ? included : excluded).append(card);
  }
  for (const row of data.skipped) excluded.append(element("p", [decision(row), row.collection, row.edge_id,
    row.passage_id || row.source_ids?.join(", ")].filter(Boolean).join(" · ")));
  if (excluded.childElementCount === 1) excluded.append(element("p", "No other candidates were recorded."));
  const apply = reviewButton("Apply evidence changes", () => {
    const changes = {};
    for (const [pid, input] of boxes) if (input.checked !== selected.has(pid)) changes[pid] = input.checked;
    const order = [...area.querySelectorAll(".review-row")].map(card => card.dataset.pid).filter(id => boxes.get(id).checked);
    return save("evidence", {changes, order});
  }, true);
  apply.dataset.apply = "";
  area.append(apply);
}

function reviewHistory(panel, data, fetchVersion, save) {
  const section = reviewSection(panel, "Compare versions · " + data.history.length);
  const left = versionPicker(data.history, "First version");
  const right = versionPicker(data.history, "Second version");
  right.selectedIndex = Math.min(1, data.history.length - 1);
  const columns = element("div", "", "review-columns");
  section.append(left, right, reviewButton("Compare", async () => {
    const pair = await Promise.all([left.value, right.value].map(id => fetchVersion(id)));
    columns.replaceChildren();
    for (const [i, item] of pair.entries()) {
      const box = versionView(item, pair[1-i], data.included);
      if (item.commentary.paragraphs?.length) box.append(reviewButton("Restore this commentary", () =>
        save("restore", {version_id: item.revision_id})));
      columns.append(box);
    }
  }), columns);
  const log = reviewSection(section, "Revision record");
  for (const entry of data.history) {
    const item = reviewSection(log, [entry.kind, entry.version_id.slice(0, 8), new Date(entry.created).toLocaleString(),
      entry.detached && "Separate result · inputs changed during this run"].filter(Boolean).join(" · "));
    item.append(element("pre", JSON.stringify(entry.details, null, 2)));
  }
}

function reviewPrior(panel, session, data, fetchVersion) {
  const versions = data.parent_history?.filter(v => v.details.answer);
  if (!versions?.length) return;
  const section = reviewSection(panel, "Prior interpretation · optional");
  const picker = versionPicker(versions, "Parent commentary");
  if (versions.some(v => v.version_id === data.inherited_answer)) picker.value = data.inherited_answer;
  const preview = element("div");
  picker.onchange = () => preview.replaceChildren();
  section.append(picker, reviewButton("Preview parent commentary", async () => {
    const version = await fetchVersion(picker.value, session.parent_id);
    if (version.revision_id !== picker.value) return;
    const label = reviewCheck("Supply this interpretation to the next operation only");
    label.firstChild.id = "include-prior";
    label.firstChild.value = picker.value;
    preview.replaceChildren(versionView(version), label);
  }), preview);
}

function reviewWarnings(target, rows, session, passages, fetchVersion) {
  const labels = { ranked: "Evaluated in a scoring batch", cited: "Cited directly", exposed: "Supplied without citation · influence uncertain",
    prior: "Prior interpretation supplied · influence uncertain", inherited: "Inherited only · no recorded use",
    rediscovered: "Also discovered locally", semantic: "Semantic search input", expansion: "Graph expansion" };
  for (const row of rows) {
    const box = element("div", "", "review-row");
    box.append(element("strong", [row.title, labels[row.kind], row.route].filter(Boolean).join(" · ")));
    if (row.operation_id) box.append(element("p", "Revision " + row.revision_id + " · Operation " + row.operation_id, "passage-meta"));
    if (session) {
      for (const p of row.paragraphs || []) {
        box.append(reviewButton("¶" + p.number + " · " + p.other_support.length + " other citations",
          () => byId("saved-paragraph-" + p.number)?.focus()));
      }
      if (row.kind === "prior") {
        const preview = element("div");
        box.append(reviewButton("Open supplied interpretation", async () => {
          preview.replaceChildren(versionView(await fetchVersion(row.revision_id, row.branch_id)));
        }), preview);
      }
      for (const id of [row.passage_id, ...(row.discoveries || [])]) {
        if (passages.has(id)) box.append(reviewButton(passages.get(id).title, () => byId("saved-passage-" + id)?.focus()));
      }
    }
    target.append(box);
  }
}

function reviewUpdates(panel, session, data, passages, fetchVersion, save) {
  const rows = data.changes?.items || [];
  if (!rows.length && !data.warnings?.length) return;
  const section = reviewSection(panel, "Review changes · " + rows.length + " parent updates");
  reviewWarnings(section, data.warnings, session, passages, fetchVersion);
  if (!rows.length) return;
  section.append(element("p", "Choose which updates to accept. Unchecked changes keep your earlier inputs. Local discoveries and manual decisions are preserved."));
  const choices = new Map();
  for (const row of rows) {
    const label = reviewCheck(row.key === "commentary" ? "Accept revised parent commentary" :
      (row.proposed ? "Add " : "Remove ") + row.title);
    choices.set(row.key, label.firstChild);
    const text = v => row.key === "commentary" ? v?.slice(0, 8) || "None" : v ? "Included" : "Excluded";
    const card = element("div", "", "review-row");
    card.append(label, element("p", ["Inherited " + text(row.inherited), "Proposed " + text(row.proposed),
      "Local " + text(row.local), row.discovered && "Independent discovery",
      row.manual != null && "Manual override"].filter(Boolean).join(" · ")));
    if (row.quote) card.append(element("blockquote", row.quote));
    if (row.key === "commentary") {
      const preview = element("div", "", "review-columns");
      card.append(reviewButton("Compare parent answers", async () => {
        preview.replaceChildren();
        for (const version of [row.inherited, row.proposed]) {
          if (version) preview.append(versionView(await fetchVersion(version, session.parent_id)));
        }
      }), preview);
    }
    section.append(card);
  }
  function apply(keep) {
    return save("sync", {parent_revision_id: data.changes.revision_id,
      choices: Object.fromEntries([...choices].map(([key, input]) => [key, !keep && input.checked]))});
  }
  section.append(reviewButton("Save decisions", () => apply(false), true),
    reviewButton("Keep previous snapshot", () => apply(true)));
}

function reviewCorrections(panel, session, data, passages, path, query, save) {
  if (!data.corrections.length) return;
  const section = reviewSection(panel, "Source corrections · " + data.corrections.length);
  for (const row of data.corrections) {
    const box = element("div", "", "review-row");
    const comparison = element("div");
    box.append(element("strong", passages.get(row.passage_id).title + " · " + row.edition));
    if (row.resolved) box.append(reviewButton("Compare wording", async () => {
      const result = await request(path + "/correction?" + query({correction_id: row.id}));
      const columns = element("div", "", "review-columns");
      const revised = element("div");
      revised.append(...result.new.map(wording));
      columns.append(wording(result.old), revised);
      comparison.replaceChildren(columns, reviewButton("Adopt correction", () =>
        save("correction", {accept: true, correction_id: row.id, fingerprint: result.fingerprint}), true));
    }));
    else box.append(element("p", "Unresolved match · No verified replacement span."));
    box.append(reviewButton("Keep original", () => save("correction", {accept: false, correction_id: row.id})), comparison);
    section.append(box);
  }
}

function reviewRepeat(panel, session, data, model, save, post) {
  const section = reviewSection(panel, "Re-explore · " + data.affected.length + " affected descendants");
  section.append(element("p", "Repeat search, scoring and commentary. Descendants use their own saved settings and accepted inputs."));
  const preset = element("select");
  preset.setAttribute("aria-label", "Re-exploration effort");
  preset.add(new Option("Keep current effort", ""));
  for (const level of ["low", "medium", "high"]) preset.add(new Option("Reset to " + level, level));
  section.append(preset);
  const fields = {};
  if (session.retrieval && session.branch_id) {
    const controls = reviewSection(section, "Adjust retrieval settings");
    for (const [key, value] of Object.entries(session.retrieval.effective)) {
      const label = element("label", key.replaceAll("_", " ") + " ");
      const input = fields[key] = element("input");
      input.type = "number";
      input.placeholder = String(value);
      label.append(input);
      controls.append(label);
    }
  }
  const scope = reviewCheck("Also re-explore the affected branches below");
  if (data.affected.length) section.append(scope);
  for (const item of data.affected) {
    const link = element("a", item.question + " · " + item.model);
    link.href = branchLink(session.session_id, item.branch_id);
    section.append(link);
    reviewWarnings(section, item.warnings);
  }
  const stop = reviewButton("Stop re-exploration", () => post("stop", {}));
  stop.hidden = true;
  const run = reviewButton("Re-explore this branch", async () => {
    const overrides = Object.fromEntries(Object.entries(fields).filter(([, f]) => f.value).map(([k, f]) => [k, Number(f.value)]));
    stop.hidden = false;
    try {
      await save("re-explore", {model: model.value, preset: preset.value || undefined, overrides,
        prior_version: chosenPrior(), note_versions: chosenNotes(), descendants: scope.firstChild.checked
          ? Object.fromEntries(data.affected.map(x => [x.branch_id, x.revision_id])) : undefined});
    } finally { stop.hidden = true; }
  }, true);
  scope.firstChild.onchange = () => {
    run.textContent = scope.firstChild.checked ? "Re-explore selected branches" : "Re-explore this branch";
  };
  section.append(run, stop);
}

async function renderRevisions(session, current) {
  const panel = byId("revision-panel");
  panel.replaceChildren();
  if (session.pruned_by || session.status === "running") return;
  const path = "/api/research/" + session.session_id + "/review";
  const branch = session.branch_id;
  const query = (params, bid = branch) => new URLSearchParams(bid ? {...params, branch_id: bid} : params);
  const post = (action, body) => request(path + "/" + action,
    {branch_id: branch, revision_id: session.revision_id, ...body});
  async function fetchVersion(id, bid = branch) {
    const v = await request(path + "/version?" + query({version_id: id}, bid));
    v.owner = {...session, ...v, branch_id:bid, result:{passages:v.passages}};
    return v;
  }
  const message = element("p", "", "dialog-note");
  message.setAttribute("role", "status");
  message.id = "review-message";
  const save = async (action, body) => {
    message.textContent = action === "revise" ? "Writing commentary…" : action === "re-explore" ? "Re-exploring…" : "Saving…";
    const result = await post(action, body);
    if (current !== historyRequest && action !== "re-explore") return;
    if (location.hash !== hash) return;
    await openEvidence(session.session_id);
    if (result.results) {
      const summary = result.results.map(item => {
        const name = data.affected.find(x => x.branch_id === item.branch_id)?.question || session.question;
        return [name, item.status, item.detached && "Separate result saved because inputs changed", item.error]
          .filter(Boolean).join(" · ");
      });
      showError("saved-message", summary.join(" / "));
    }
  };
  const hash = location.hash;
  let data;
  try {
    data = await request(path + "?" + query({}));
    if (current !== historyRequest || session.revision_id !== data.revision_id) return;
    panel.hidden = false;
    panel.append(message);
    if (session.status === "pending") {
      reviewPrior(panel, session, data, fetchVersion);
      panel.hidden = panel.childElementCount === 1;
      return;
    }
    const passages = new Map(session.result.passages.map(p => [p.id, p]));
    panel.prepend(element("h2", "Evidence review"));
    if (data.running) {
      panel.append(element("p", "Re-exploration in progress. You can continue editing this selection."),
        reviewButton("Stop re-exploration", () => post("stop", {})),
        reviewButton("Refresh results", () => openEvidence(session.session_id)));
    }
    for (const note of session.commentary?.researcher_notes || []) {
      panel.append(element("p", "Researcher note supplied · " + note.author + " · " + note.version_id, "passage-meta"));
    }
    if (session.commentary?.prior) {
      panel.append(element("p", "Prior interpretation supplied · " + session.commentary.prior.revision_id, "passage-meta"));
    }
    if (session.evidence_changed) panel.append(element("strong", "Evidence changed", "manual-status"),
      element("p", "The saved commentary still uses its earlier selection. Revise when ready."));
    if (data.coverage.length) {
      const coverage = reviewSection(panel, "Commentary coverage · " +
        data.coverage.filter(x => x.links.length).length + " of " + data.coverage.length + " discussed");
      coverage.append(coverageList(data.coverage, passages, n => byId("saved-paragraph-" + n)?.focus()));
    }
    const last = data.history[0];
    if (last.detached) panel.append(element("p", "A separate result is available in Compare versions. Inputs changed during the run.", "manual-status"));
    if (last.details.diff) {
      const diff = reviewSection(panel, "Latest re-exploration · " + last.details.status);
      if (last.details.error) diff.append(element("p", last.details.error));
      for (const [kind, ids] of Object.entries(last.details.diff)) {
        diff.append(element("p", kind + " (" + ids.length + ") · " + ids.map(id => passages.get(id)?.title || id).join(", ")));
      }
    }
    if (data.local_warnings.length) {
      reviewWarnings(reviewSection(panel, "Uses of removed evidence"), data.local_warnings, session, passages, fetchVersion);
    }
    reviewCorrections(panel, session, data, passages, path, query, save);
    reviewUpdates(panel, session, data, passages, fetchVersion, save);
    reviewSelection(panel, session, data, passages, path, query, save);
    reviewHistory(panel, data, fetchVersion, save);
    reviewPrior(panel, session, data, fetchVersion);
    const model = element("select");
    model.setAttribute("aria-label", "Commentary model");
    model.replaceChildren(...Array.from(byId("ask-model").options, opt => opt.cloneNode(true)));
    model.value = session.model;
    const revise = reviewButton("Revise commentary", () => save("revise",
      {model: model.value, prior_version: chosenPrior(), note_versions: chosenNotes()}), true);
    revise.disabled = !data.included.length;
    panel.append(model, revise);
    if (!data.running) reviewRepeat(panel, session, data, model, save, post);
  } catch (error) {
    if (current !== historyRequest) return;
    panel.hidden = false;
    message.textContent = "Evidence review unavailable. " + error.message;
    panel.append(message);
  }
}
