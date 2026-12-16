"use strict";

// All views, including preview and discussion targets, use the same projected items.
// The server validates every version and rechecks the preview under the write lock.
function peerAction(text, action, primary = false) {
  const button = reviewButton(text, async () => {
    if (demonstration) return;
    if (button.nextElementSibling?.matches(".peer-error")) button.nextElementSibling.remove();
    try {
      await action();
    } catch (error) {
      const message = element("p", error.message, "notice notice-error peer-error");
      message.setAttribute("role", "alert");
      button.after(message);
      message.scrollIntoView({block: "center"});
    }
  }, primary);
  return button;
}

function peerLink(label, route) {
  const link = element("a", label);
  link.href = "#history" + route;
  return link;
}

function peerDate(date) {
  return new Date(date).toLocaleString();
}

function peerFocus(box) {
  box.tabIndex = -1;
  box.focus({preventScroll: true});
  box.scrollIntoView({block: "start"});
}

function peerReviews(box, records) {
  if (!records.length) return;
  box.append(element("h3", "Contribution reviews"));
  for (const r of records) {
    const label = [r.reviewer ? "From " + r.author : "To " + r.owner, peerDate(r.created),
      r.decided ? "Decided" : r.requested ? "Revision requested" : "Awaiting review"].join(" · ");
    const line = element("p");
    line.append(peerLink(label, "/review/" + r.id));
    box.append(line);
  }
}

async function peerInbox() {
  const box = byId("peer-inbox");
  box.replaceChildren();
  box.hidden = true;
  try {
    const data = await request("/api/peer");
    if (location.hash !== "#history" || !(data.shares.length || data.proposals.length)) return;
    box.replaceChildren(element("h2", "Shared research"));
    for (const s of data.shares) {
      const line = element("p");
      line.append(peerLink("From " + s.author + " · " + s.count + " selected · " + peerDate(s.created), "/shared/" + s.id));
      box.append(line);
    }
    peerReviews(box, data.proposals);
  } catch (error) {
    box.replaceChildren(element("p", error.message));
  }
  box.hidden = false;
}

function peerLineage(box, lineage) {
  if (!lineage.length) return;
  const list = reviewSection(box, "Research lineage · " + lineage.length);
  for (const record of lineage) {
    list.append(element("p", [record.author, peerDate(record.created), "Session " + record.source,
      "Shared version " + record.id].join(" · ")));
  }
}

function peerDiscussion(box, review, target, title) {
  const comments = review.comments.filter(c => c.target.key === target.key &&
    c.target.id === target.id && c.target.kind === target.kind);
  const section = reviewSection(box, "Discuss " + title + " · " + comments.length);
  section.className = "peer-thread";
  section.open = Boolean(comments.length);
  const editor = element("div");
  function compose(thread) {
    const field = element("textarea");
    field.maxLength = 10000;
    field.placeholder = thread ? "Reply to this thread" : "Comment on this " + target.kind;
    field.setAttribute("aria-label", field.placeholder);
    const revision = reviewCheck("Request revision before acceptance");
    editor.replaceChildren(field);
    if (review.reviewer && !review.decisions && review.id === review.versions[0].id) editor.append(revision);
    editor.append(peerAction(thread ? "Send reply" : "Post comment", async () => {
      if (!field.value.trim()) return field.focus();
      await request("/api/peer/comment", {version_id: review.id, thread_id: thread,
        target: thread ? undefined : target, text: field.value, request_revision: revision.firstChild.checked});
      if (editor.isConnected) await peerPage("review", review.id, target);
    }, true));
    field.focus();
  }
  for (const root of comments.filter(c => c.id === c.thread)) {
    const thread = element("div", "", "peer-thread-body");
    for (const c of comments.filter(c => c.thread === root.id)) {
      thread.append(element("strong", [c.author, peerDate(c.created), c.revision && "Revision requested"].filter(Boolean).join(" · ")),
        element("p", c.body), peerAction("Show " + title, () => peerFocus(box)));
    }
    thread.append(peerAction("Reply", () => compose(root.id)));
    section.append(thread);
  }
  section.append(peerAction("New comment", () => compose()), editor);
  if (demonstration && review.practiceDraft && target.kind === "paragraph") {
    section.open = true;
    compose();
    editor.querySelector("textarea").value = review.practiceDraft;
    editor.querySelector("textarea").readOnly = true;
    editor.querySelector("input").checked = true;
  }
  box.dataset.peerTarget = JSON.stringify([target.key, target.kind, target.id]);
}

function peerItem(item, review, owner) {
  const card = element("article", "", "peer-item");
  card.append(element("h3", item.question), element("p", [item.kind, item.authors.join(", "), peerDate(item.created),
    item.model, item.status, item.version_id.slice(0, 8)].filter(Boolean).join(" · "), "passage-meta"));
  if (review?.decisions) card.append(element("strong", "Decision · " + peerDecision(review.decisions[item.key])));
  const quotes = new Map();
  const cite = (row, id) => {
    const ref = quotes.get(id);
    if (!ref) return;
    const button = peerAction("[" + ref.number + "]", () => {
      ref.box.open = true;
      peerFocus(ref.box);
    });
    row.append(" ", citationTooltip(button, ref.title));
  };
  for (const [index, passage] of item.passages.entries()) {
    const box = element("details");
    box.append(element("summary", "[" + (index + 1) + "] " + passage.title), wording(passage));
    if (owner) selectable(box.querySelector("blockquote"), owner, item.kind === "branch" ?
      {kind:"passage", passage_id:passage.id} : {kind:"evidence", index});
    if (review) peerDiscussion(box, review, {key: item.key, kind: "passage", id: passage.id}, "passage " + (index + 1));
    box.open = Boolean(box.querySelector(".peer-thread[open]"));
    quotes.set(passage.id, {box, number: index + 1, title: passage.title});
  }
  for (const [i, para] of item.paragraphs.entries()) {
    const kind = item.kind === "branch" ? "paragraph" : "claim";
    const row = element("div", "", "peer-paragraph");
    if (para.finding) row.append(element("strong", para.finding));
    row.append(selectable(element("p", para.text), owner,
      {kind:item.kind === "branch" ? "commentary" : "finding", index:i}));
    for (const id of para.citations) cite(row, id);
    if (review) peerDiscussion(row, review, {key: item.key, kind, id: String(i + 1)}, kind + " " + (i + 1));
    card.append(row);
  }
  const labels = new Map(item.graph.nodes.map(n => [n.id, n.label]));
  for (const edge of item.graph.edges) {
    const row = element("div", "", "peer-edge");
    row.append(element("strong", [labels.get(edge.source), edge.predicate || edge.label, labels.get(edge.target)].join(" → ")));
    for (const id of edge.evidence) cite(row, id);
    if (review) peerDiscussion(row, review, {key: item.key, kind: "edge", id: edge.id}, "relationship");
    card.append(row);
  }
  for (const ref of quotes.values()) card.append(ref.box);
  return card;
}

function peerPayload(box, payload, shared) {
  peerLineage(box, payload.lineage);
  for (const item of payload.items) {
    const parent = payload.items.find(i => i.key === item.parent);
    if (parent) box.append(element("p", "From branch “" + parent.question + "”"));
    box.append(peerItem(item, null, shared && {shared, key:item.key}));
  }
  for (const key of payload.deletions) box.append(element("p", "Disclosed removal · " + key));
}

function peerSnapshot(box, data) {
  box.append(element("h1", "Research shared by " + data.author),
    element("p", "Read-only · " + peerDate(data.created) + " · " + data.id),
    element("p", "Citations open saved quotations. Additional source text requires separate access."));
  if (data.can_fork && data.payload.items.length) {
    box.append(peerAction("Fork this version", async () => {
      const result = await request("/api/peer/fork", {version_id: data.id});
      location.hash = "#history/" + result.session_id;
    }, true));
  }
  if (!data.can_fork) box.append(peerLink("Return to my research", "/" + data.source));
  peerPayload(box, data.payload, data.can_fork && data.id);
}

async function peerPage(route, id, target) {
  const current = ++historyRequest;
  const box = byId("peer-page");
  box.replaceChildren(peerLink("← Ask history", ""));
  try {
    const data = await request("/api/peer/" + (route === "shared" ? "snapshot" : "review") + "?version_id=" + id);
    if (current !== historyRequest) return;
    if (route === "shared") peerSnapshot(box, data);
    else peerReview(box, data);
    const focus = target && [...box.querySelectorAll("[data-peer-target]")].find(
      el => el.dataset.peerTarget === JSON.stringify([target.key, target.kind, target.id]));
    peerFocus(focus || box);
  } catch (error) {
    if (current === historyRequest) box.append(element("p", error.message, "notice notice-error"));
  }
}

async function peerSelect(box, session, options) {
  const url = "/api/research/" + session;
  const [book, syntheses] = await Promise.all([request(url + "/notebook"), request(url + "/synthesis")]);
  peerForm(box, session, options, book.branches.filter(b => !book.fork_container || b.branch_id), syntheses);
  peerFocus(box);
}

function peerForm(box, session, {invitation, contribute, previous}, branches, syntheses) {
  const form = element("div", "", "peer-form");
  const preview = element("div", "", "peer-preview");
  const title = previous ? "Submit a revision" : contribute ? "Propose selected work" :
    invitation ? "Update " + invitation.reader + "’s invitation" : "Invite a reader";
  box.replaceChildren(element("h3", title), form, preview);
  const reader = element("input");
  if (!contribute && !invitation) {
    reader.type = "text";
    reader.placeholder = "Reader’s username";
    reader.setAttribute("aria-label", reader.placeholder);
    form.append(reader);
  }
  form.append(element("p", "Choose exact versions. Each synthesis includes its supporting quotations. Private notes, search records and document access stay separate."));
  const selections = [], deletions = [];
  function choose(key, name, versions, head) {
    const row = element("div", "", "peer-choice");
    const check = reviewCheck(name);
    const select = element("select");
    select.setAttribute("aria-label", "Share version of " + name);
    for (const v of versions) select.add(new Option([v.kind || v.status, peerDate(v.created), v.version_id.slice(0, 8)].join(" · "), v.version_id));
    select.value = head;
    row.append(check, select);
    const evidence = element("div");
    select.onchange = () => evidence.replaceChildren();
    if (key.startsWith("branch:")) row.append(peerAction("Choose excerpts", async () => {
      const version = select.value;
      const item = await request("/api/peer/item?" + new URLSearchParams({session_id: session, key, version_id: version}));
      if (version !== select.value) return;
      check.firstChild.checked = true;
      preview.replaceChildren();
      evidence.replaceChildren(element("p", "Clear excerpts to withhold them. Paragraphs or relationships citing those excerpts will also be withheld."));
      for (const p of item.passages) {
        const choice = reviewCheck(p.title, true);
        choice.firstChild.value = p.id;
        evidence.append(choice, element("blockquote", p.quote));
      }
    }));
    row.append(evidence);
    form.append(row);
    selections.push(() => check.firstChild.checked && {key, version_id: select.value,
      passages: evidence.childElementCount ? [...evidence.querySelectorAll("input:checked")].map(c => c.value) : undefined});
  }
  for (const b of branches) {
    if (["running", "pending"].includes(b.status)) continue;
    choose("branch:" + (b.branch_id || ""), (b.branch_id ? "Branch" : "Original Ask") + " · " + b.question, b.versions, b.revision_id);
  }
  const series = new Map();
  for (const s of syntheses) {
    if (!["complete", "partial"].includes(s.status)) continue;
    if (!series.has(s.series_id)) series.set(s.series_id, []);
    series.get(s.series_id).push(s);
  }
  for (const [id, list] of series) choose("synthesis:" + id, "Synthesis · " + list[0].question, list, list[0].version_id);
  if (invitation) form.append(element("p", "This replaces the current reader view. Omitting a branch leaves independent forks untouched."));
  for (const [key, title] of Object.entries(invitation?.deletable || {})) {
    const check = reviewCheck("Disclose deletion · " + title);
    form.append(check);
    deletions.push(() => check.firstChild.checked && key);
  }
  form.oninput = form.onchange = () => preview.replaceChildren();
  const show = peerAction("Preview selection", async () => {
    const draft = {session_id: session, selections: selections.map(f => f()).filter(Boolean),
      recipient: reader.value || undefined, invitation_id: invitation?.id, contribute, previous_id: previous,
      deletions: deletions.map(f => f()).filter(Boolean)};
    const slot = element("div");
    preview.replaceChildren(slot);
    const data = await request("/api/peer/preview", draft);
    if (!slot.isConnected) return;
    peerPreview(slot, data, draft);
    peerFocus(preview);
  }, true);
  show.classList.add("peer-show");
  form.append(show, peerAction("Cancel", () => box.replaceChildren()));
}

function peerPreview(box, data, draft) {
  box.append(element("h3", "Visible to " + data.recipient),
    element("p", "Check questions, commentary and quotations for sensitive details. Recipients can keep independent forks even after withdrawal."));
  peerPayload(box, data.payload);
  const send = peerAction(draft.contribute ? "Submit for review" : "Publish selection", async () => {
    const result = await request("/api/peer/publish", {...draft, fingerprint: data.fingerprint});
    if (box.isConnected) location.hash = "#history/" + (draft.contribute ? "review/" : "shared/") + result.version_id;
  }, true);
  send.classList.add("peer-send");
  box.append(send);
}

function peerDecision(action) {
  return {keep: "Kept local", take: "Accepted", copy: "Accepted as a separate copy"}[action];
}

function peerDifferences(base, item) {
  if (!base) return ["New selection"];
  const changes = [];
  if (JSON.stringify(base.paragraphs) !== JSON.stringify(item.paragraphs)) changes.push("Revised text or citations");
  const key = p => JSON.stringify([p.collection, p.source.document_id, p.source.chunk_id, p.source.source_revision, p.quote]);
  const before = new Set(base.passages.map(key));
  const after = new Set(item.passages.map(key));
  const added = [...after].filter(id => !before.has(id)).length;
  const removed = [...before].filter(id => !after.has(id)).length;
  if (added) changes.push(added + " added");
  if (removed) changes.push(removed + " missing");
  if (JSON.stringify(base.graph) !== JSON.stringify(item.graph)) changes.push("Changed relationships");
  if (base.status !== item.status) changes.push("Completion status changed");
  if (base.model !== item.model) changes.push("Model changed");
  if (base.question !== item.question) changes.push("Question changed");
  return changes;
}

function peerComparison(box, plan) {
  box.replaceChildren(element("h3", "Compare work from " + plan.author),
    element("p", "Baseline " + plan.baseline + " · incoming " + plan.version_id),
    element("p", "Choose for each item. Accepting replaces the selected item’s evidence and commentary. Earlier versions and independent pins remain available."));
  const choices = new Map();
  for (const r of plan.rows) {
    const row = element("section", "", "peer-change");
    const grid = element("div", "", "peer-columns");
    row.append(element("h3", (r.incoming || r.base || r.local)?.question || r.key));
    if (r.deleted) row.append(element("strong", "Explicitly disclosed deletion · " + r.descendants.length + " local descendants"));
    if (r.affected?.length) {
      const affected = reviewSection(row, "Review affected descendants");
      for (const b of r.affected) affected.append(element("p", b.question + " · " + b.revision_id.slice(0, 8)));
    }
    if (r.conflict) row.append(element("p", r.commentary_conflict ? "Both researchers revised the commentary." :
      "Local work differs from the shared starting point.", "manual-status"));
    for (const p of r.pinned) row.append(element("p", "Pinned evidence missing from the incoming version · " + p.title + " · " + p.quote, "manual-status"));
    for (const [title, item] of [["Shared baseline", r.base], ["Incoming", r.incoming], ["My current work", r.local]]) {
      const column = element("div");
      column.append(element("strong", title));
      if (item && item !== r.base) {
        const changes = peerDifferences(r.base, item);
        column.append(element("p", changes.join(" · ") || "Unchanged", "passage-meta"));
      }
      column.append(item ? peerItem(item) : element("p", title === "Incoming" ? "Removed" : "Absent"));
      grid.append(column);
    }
    const action = element("select");
    action.setAttribute("aria-label", "Decision for " + (r.incoming || r.local || r.base)?.question);
    action.add(new Option("Choose a decision…", ""));
    action.add(new Option("Keep my work · decline", "keep"));
    if (!r.deleted || r.local) action.add(new Option(r.deleted ? "Move local subtree to Recycle Bin" :
      r.pinned.length ? "Accept and retain my pins" : "Accept incoming", "take"));
    if (r.local && r.incoming) action.add(new Option("Keep both as separate copies", "copy"));
    choices.set(r.key, action);
    row.append(grid, action);
    box.append(row);
  }
  if (!plan.rows.length) box.append(element("p", "No changes to apply. Omitted items stay in your fork."));
  if (plan.requested) return box.append(element("p", "Waiting for a revised submission."));
  const apply = peerAction("Save decisions", async () => {
    for (const choice of choices.values()) if (!choice.value) return choice.focus();
    await request("/api/peer/apply", {session_id: plan.session_id, version_id: plan.version_id,
      fingerprint: plan.fingerprint, choices: Object.fromEntries([...choices].map(([key, el]) => [key, el.value]))});
    if (!box.isConnected) return;
    if (plan.proposal) await peerPage("review", plan.version_id);
    else await openEvidence(plan.session_id);
  }, true);
  apply.classList.add("peer-apply");
  box.append(apply);
}

async function peerCompare(box, sid, vid) {
  const plan = await request("/api/peer/compare", {session_id: sid, version_id: vid});
  peerComparison(box, plan);
  peerFocus(box);
}

function peerPair(work, prior, data) {
  const pair = element("div", "", "peer-columns peer-pair");
  for (const [title, version] of [["Previous submission", prior], ["Current submission", data]]) {
    const column = element("div");
    column.append(element("h3", title), ...version.items.map(i => peerItem(i)));
    pair.append(column);
  }
  work.replaceChildren(pair);
}

function peerReview(box, data) {
  box.append(element("h1", "Contribution from " + data.author + " to " + data.owner),
    peerLink("Open my research", "/" + data.session_id),
    element("p", "Submitted " + peerDate(data.created) + " · shared baseline " + data.baseline));
  const nav = element("div", "", "book-tools");
  for (const [i, version] of data.versions.entries()) {
    const title = "Submission " + (data.versions.length - i);
    nav.append(version.id === data.id ? element("strong", title) : peerLink(title, "/review/" + version.id));
  }
  const work = element("div");
  box.append(nav, work);
  if (data.previous) nav.append(peerAction("Compare submissions", async () => {
    const prior = await request("/api/peer/review?version_id=" + data.previous);
    peerPair(work, prior, data);
    peerFocus(work);
  }));
  if (data.requested) box.append(element("p", "Revision requested. The discussion stays with this submission.", "manual-status"));
  if (data.id === data.versions[0].id && !data.decisions) {
    if (data.reviewer) nav.append(peerAction("Compare with my research", () => peerCompare(work, data.session_id, data.id), true));
    else if (data.active) nav.append(peerAction("Prepare revision", () => peerSelect(work, data.session_id,
      {contribute: true, previous: data.id}), true));
  }
  for (const item of data.items) box.append(peerItem(item, data));
}

function peerHistory(box, sid, records) {
  if (!records.length) return;
  const log = reviewSection(box, "Decision history · " + records.length);
  for (const record of records) {
    const h = record.history;
    const entry = reviewSection(log, [peerDate(record.created), record.actor, "from " + h.author, record.id.slice(0, 8)].join(" · "));
    entry.append(element("p", "Shared baseline " + h.baseline +
      (record.packet ? " · incoming " + record.packet : " · shared version deleted")));
    if (h.proposal && record.packet) entry.append(peerLink("Reopen submission", "/review/" + record.packet));
    for (const d of h.decisions) {
      const row = element("div");
      row.append(element("p", [peerDecision(d.action), d.key, d.authors?.join(", "), d.incoming].filter(Boolean).join(" · ")));
      const view = element("div");
      for (const [label, key, version_id] of [["Before", d.local_key, d.before], ["After", d.result_key, d.after]]) {
        if (version_id) row.append(peerAction(label + " · " + version_id.slice(0, 8), async () => {
          const item = await request("/api/peer/item?" + new URLSearchParams({session_id: sid, key, version_id}));
          view.replaceChildren(peerItem(item));
        }));
      }
      row.append(view);
      entry.append(row);
    }
  }
}

function peerDashboard(box, sid, data) {
  const tools = element("div", "", "book-tools");
  const work = element("div", "", "peer-work");
  box.replaceChildren(element("h2", "Sharing and peer review"), tools);
  tools.append(peerAction("Invite a reader", () => peerSelect(work, sid, {})));
  if (data.fork) {
    const f = data.fork;
    peerLineage(box, f.lineage);
    if (f.incoming) {
      tools.append(peerAction("Propose selected work", () => peerSelect(work, sid, {contribute: true})));
      if (f.incoming !== f.latest) tools.append(peerAction("Compare shared update", () => peerCompare(work, sid, f.incoming), true));
    } else box.append(element("p", "Invitation closed. This independent fork remains yours."));
  }
  for (const inv of data.invitations) {
    const row = element("div", "", "book-tools peer-invite");
    if (inv.revoked) row.append(element("span", "Invitation withdrawn · " + (inv.reader || "Former user")));
    else row.append(peerLink("View as " + inv.reader, "/shared/" + inv.current),
      peerAction("Update selection", () => peerSelect(work, sid, {invitation: inv})),
      peerAction("Withdraw invitation", async () => {
        if (!window.confirm("End access for " + inv.reader + "? Existing forks, proposals and separate document grants remain.")) return;
        await request("/api/peer/revoke", {invitation_id: inv.id, version_id: inv.current});
        if (row.isConnected) await openEvidence(sid);
      }));
    box.append(row);
  }
  box.append(work);
  peerReviews(box, data.proposals);
  peerHistory(box, sid, data.history);
  box.hidden = false;
}

async function peerPanel(session, current) {
  const box = byId("peer-panel");
  const sid = session.session_id;
  try {
    const data = await request("/api/peer?session_id=" + sid);
    if (historyRequest === current) peerDashboard(box, sid, data);
  } catch (error) {
    if (historyRequest !== current) return;
    box.replaceChildren(element("p", error.message));
    box.hidden = false;
  }
}
