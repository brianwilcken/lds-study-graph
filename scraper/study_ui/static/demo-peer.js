"use strict";

// Public Alma excerpts and fictional collaborators. No account data or API calls.
function examplePeer(state) {
  const {first, second, seed, match, passages} = recording;
  const box = byId("peer-panel");
  const base = {key: "branch:" + first.branch_id, kind: "branch", version_id: first.revision_id, model: first.model,
    question: first.question, created: first.created_at, authors: ["Mara"], graph: {nodes: [], edges: []},
    passages: [passages[seed], passages[match]], paragraphs: [
      {text: "The listener knows that the seed has begun to grow.", citations: [seed]}]};
  const incoming = {...base, version_id: "edition2", passages: [passages[seed]], paragraphs: [
    {text: "Verse 34 limits this certainty to the growth already observed.", citations: [seed]}]};
  const local = {...base, version_id: "edition3", authors: ["Mara", "Eli"], paragraphs: [
    {text: "Knowing that the seed grew leaves the listener responsible for its nourishment.", citations: [seed, match]}]};
  const submission = {...local, passages: [passages[seed]], paragraphs: [{...local.paragraphs[0], citations: [seed]}]};
  const lineage = [{author: "Mara", source: "Alma study", id: "edition1", created: first.created_at}];
  const invitation = {reader: "Eli", current: "edition1", deletable: {}};
  const payload = {items: [base], lineage: [], deletions: []};
  const data = {invitations: [], proposals: [], history: []};
  if (state.startsWith("merge-") || state === "proposal-start") {
    data.fork = {lineage, latest: "edition1", incoming: "edition2"};
  }
  if (state === "share-update" || state === "share-end") data.invitations.push(invitation);
  if (state === "share-closed") data.invitations.push({...invitation, revoked: second.created_at});
  peerDashboard(box, "example", data);
  const work = box.querySelector(".peer-work");
  if (["share-choose", "share-preview", "proposal-submit"].includes(state)) {
    const contribute = state === "proposal-submit";
    const choices = [first, second].map(b => ({...b, versions: [{version_id: b.revision_id, kind: "Original", created: b.created_at}]}));
    peerForm(work, "example", {contribute}, choices, []);
    if (!contribute) {
      const reader = work.querySelector("input[type=text]");
      reader.value = "Eli";
      reader.readOnly = true;
    }
    work.querySelector("input[type=checkbox]").checked = state !== "share-choose";
    if (contribute) peerPreview(work.querySelector(".peer-preview"), {recipient: "Mara", payload: {...payload, items: [submission]}}, {contribute});
  }
  if (["share-check", "share-quote", "share-send"].includes(state)) peerPreview(work, {recipient: "Eli", payload}, {});
  if (state === "share-quote") work.querySelector(".peer-item details").open = true;
  if (state === "proposal-result") {
    box.replaceChildren();
    peerReview(box, {author: "Eli", owner: "Mara", created: second.created_at, session_id: "example", active: true,
      baseline: "edition1", previous: "edition1", id: "edition2", versions: [{id: "edition2"}, {id: "edition1"}],
      items: [local], comments: [], reviewer: true, decisions: {[local.key]: "copy"}});
  }
  if (state === "proposal-pair") peerPair(work, {items: [submission]}, {items: [local]});
  if (state === "merge-log") {
    peerHistory(work, "example", [{id: "entry1", packet: "edition2", actor: "Eli", created: second.created_at,
      history: {baseline: "edition1", author: "Mara", decisions: [{action: "keep", key: base.key,
        before: "edition3", after: "edition3", incoming: "edition2", authors: ["Mara"]}]}}]);
    for (const detail of work.querySelectorAll("details")) detail.open = true;
  }
  if (state === "merge-fork") {
    box.replaceChildren();
    peerSnapshot(box, {id: "edition1", author: "Mara", created: first.created_at, can_fork: true, payload});
  }
  if (state === "merge-lineage") box.querySelector("details").open = true;
  if (["merge-pins", "merge-text", "merge-keep", "merge-save", "proposal-decide"].includes(state)) {
    const proposal = state === "proposal-decide";
    peerComparison(work, {baseline: "edition1", version_id: "edition2", author: proposal ? "Eli" : "Mara",
      proposal, rows: [{key: base.key, base, incoming: proposal ? local : incoming, local: proposal ? incoming : local,
        conflict: true, commentary_conflict: true, pinned: proposal ? [] : [passages[match]]}]});
    work.querySelector("select").value = proposal ? "copy" : "keep";
  }
  if (["proposal-request", "proposal-reply", "proposal-revise", "proposal-compare"].includes(state)) {
    const prior = state === "proposal-compare" ? "edition1" : null;
    const versions = prior ? [{id: "edition2"}, {id: "edition1"}] : [{id: "edition1"}];
    const comment = {id: "c1", author: "Mara", created: second.created_at, thread: "c1", revision: true,
      body: "Can you show how verse 38 supports this reading?", target: {key: base.key, kind: "paragraph", id: "1"}};
    box.replaceChildren();
    peerReview(box, {author: "Eli", owner: "Mara", created: second.created_at, session_id: "example", active: true,
      baseline: "edition1", previous: prior, id: versions[0].id, versions, items: [prior ? local : submission], comments: prior || state === "proposal-request" ? [] : [comment],
      requested: !prior && state !== "proposal-request", reviewer: !["proposal-reply", "proposal-revise"].includes(state),
      practiceDraft: state === "proposal-request" ? comment.body : null});
  }
}
