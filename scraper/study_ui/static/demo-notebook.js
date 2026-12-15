"use strict";

// Only the isolated tutorial frame loads this file. Reconstruct each example
// from the public recording, including when a lesson resumes in the middle.
function notebookScene(state) {
  const lesson = state.split("-")[0];
  if (!["note", "pin", "synth", "preserve"].includes(lesson)) return;
  const deleted = ["preserve-retained", "preserve-archive"].includes(state);
  const pruned = !deleted && (lesson === "preserve" || ["pin-bin", "pin-pruned", "pin-unpin", "pin-empty"].includes(state));
  const tree = deleted ? {...recording.bin, recycle_bin: []} : pruned ? recording.bin : lesson === "pin" ? recording.subtree : recording.tree;
  const session = exampleSession(pruned || deleted ? "second" : "first");
  if (state === "pin-remove") {
    session.manual = {[recording.match]: false};
    session.included = session.included.filter(id => id !== recording.match);
    session.evidence_changed = true;
  }
  return {lesson, deleted, pruned, session, tree};
}

function exampleRoutes(id, scene) {
  const {first, second} = recording;
  return [first, second].flatMap(b => {
    const match = b.search.matches.find(m => m.passage_id === id);
    if (!match && b.search.seed_id !== id) return [];
    const route = {branch_id: b.branch_id, discovered_at: b.created_at};
    if (scene.deleted && b === first) return [{...route, deleted: true}];
    // Show one label per search route. The recording retains the full edge IDs.
    const steps = (match?.routes || [{route: "start"}]).map(({route, hop}) => ({route, hop}));
    const routes = steps.filter((step, i) => steps.findIndex(s => s.route === step.route && s.hop === step.hop) === i);
    return [{...route, revision_id: b.revision_id, trail: [b.branch_id], passage_id: id,
      routes, pruned: scene.pruned && b === first}];
  });
}

function exampleNote(scene, state, view, book) {
  const {seed, passages, first} = recording;
  const target = {branch_id: first.branch_id, revision_id: first.revision_id, kind: "passage",
    item_id: seed, label: passages[seed].title};
  const original = {version_id: "draft-01", created: first.created_at,
    text: "Does “in that thing” limit what the listener knows?"};
  const edited = {version_id: "draft-02", created: recording.second.created_at,
    text: "Compare the certainty in verse 34 with the call to keep faith in verse 36."};
  const revised = ["note-supply", "note-revise", "note-receipt"].includes(state);
  if (state !== "note-add" && state !== "note-write") {
    book.notes.push({target, author: "Example researcher", versions: revised ? [edited, original] : [original]});
  }
  view.populate(book);
  if (state === "note-add") {
    passageTools(byId("saved-passage-" + seed), scene.session, passages[seed]);
    return;
  }
  view.show("notes");
  if (state === "note-write" || state === "note-edit") {
    const editing = state === "note-edit";
    editNote(view, target.label, target, editing ? original : undefined);
    view.editor.querySelector("textarea").value = editing ? edited.text : original.text;
    return;
  }
  view.notes.querySelector("details").open = true;
  if (state === "note-revise" || state === "note-receipt") {
    const panel = byId("revision-panel");
    panel.hidden = false;
    panel.append(element("h2", "Evidence review"));
    if (state === "note-revise") {
      view.notes.querySelector('[value="draft-01"]').checked = true;
      view.countNotes();
    } else {
      panel.append(element("p", "Researcher note supplied · Example researcher · draft-01", "passage-meta"));
    }
    panel.append(reviewButton("Revise commentary", () => {}, true));
  }
}

function exampleSynthesis(scene, successor = false) {
  const {first, second, match, support, passages} = recording;
  const branches = successor ? [second] : [first, second];
  const selections = branches.map(b => ({branch_id: b.branch_id, revision_id: b.revision_id, head: b.revision_id}));
  // In the first run we clear the overlapping verses 29–34. The successor
  // uses all pins and the surviving branch's current selection.
  const ids = [...new Set([...branches.flatMap(b => b.included), match])].filter(id => successor || id !== support);
  const number = id => ids.indexOf(id) + 1;
  const evidence = ids.map(id => ({number: number(id), passage: passages[id],
    pin_id: id === match ? "tree" : id === support ? "growth" : undefined,
    paths: exampleRoutes(id, scene).flatMap(path => {
      if (branches.some(b => b.branch_id === path.branch_id && b.included.includes(id))) return [path];
      return id === match || id === support ? [{...path, pin_only: true}] : [];
    })}));
  const pins = [{pin_id: "tree", number: number(match), omitted: false},
    {pin_id: "growth", number: number(support) || null, omitted: !successor, citation: {
      locator: passages[support].title, chunk_id: passages[support].source.chunk_id}}];
  const question = "What does the listener know, and why keep nourishing the tree?";
  const inputs = {selections, question, pins, evidence, unavailable: [], conflicts: []};
  const seed = number(recording.seed);
  const findings = [
    {kind: "source statement", text: "Alma says the listeners know the word has sprouted. He still asks them to exercise faith.", citations: [seed]},
    {kind: "interpretation", text: successor
      ? "The warning about neglect qualifies the early signs of growth. Sprouting alone does not ensure fruit."
      : "The first signs of growth give a reason to keep nourishing the tree.", citations: [seed, number(match)]},
  ];
  if (!successor) findings.push({kind: "qualification",
    text: "Alma distinguishes faith from perfect knowledge when he speaks of hope for things unseen.",
    citations: [number(first.included.find(id => !second.included.includes(id) && id !== match))]});
  const output = {findings, pins: pins.map(p => ({...p, status: p.omitted ? "omitted" : "considered",
    reviews: p.omitted ? [] : [{batch: 1, disposition: "relevant", reason: p.pin_id === "tree" ?
      "Neglect can prevent the tree from taking root." : "Growth strengthens faith."}]})),
    batches: [{batch: 1, stage: "evidence", status: "complete", findings,
      spans: evidence.map(e => ({number: e.number, start: 0, end: e.passage.quote.length}))}]};
  return {question, inputs, output, version_id: successor ? "study-02" : "study-01", previous_id: successor ? "study-01" : null,
    status: "complete", model: first.model, created: successor ? recording.bin.recycle_bin[0].pruned_at : second.created_at,
    changes: successor || !(scene.pruned || scene.deleted) ? [] : [
      "Branch " + first.branch_id.slice(0, 8) + (scene.deleted ? " was permanently deleted." : " is in the Recycle Bin.")]};
}

async function exampleNotebook(scene, state) {
  const {session, tree, lesson} = scene;
  const {passages, match, support} = recording;
  const view = notebookPanel(session, historyRequest);
  const branches = [tree.root, ...tree.branches].map(b => ({...b, versions: [
    {version_id: b.revision_id, created: b.created_at, kind: "original"}]}));
  const book = {branches, notes: [], pins: [], local_pins: {}};
  if (lesson === "note") return exampleNote(scene, state, view, book);
  const pin = (id, key) => {
    book.local_pins[id] = key;
    book.pins.push({pin_id: key, passage: passages[id], available: true, paths: exampleRoutes(id, scene)});
  };
  if (!["pin-add", "pin-empty"].includes(state)) pin(match, "tree");
  if (lesson !== "pin") pin(support, "growth");
  const form = view.populate(book);
  if (lesson === "pin") {
    if (state === "pin-add") passageTools(byId("saved-passage-" + match), session, passages[match]);
    if (["pin-quotation", "pin-paths", "pin-pruned", "pin-unpin", "pin-empty"].includes(state)) view.show("pins");
    if (["pin-exclude", "pin-apply"].includes(state)) {
      exampleReview(session, "exclude");
      byId("revision-panel").querySelector('[data-pid="' + match + '"] input').checked = state === "pin-exclude";
    }
    return;
  }
  const old = exampleSynthesis(scene);
  if (state === "synth-start") return;
  if (["synth-question", "synth-branches", "synth-omit", "synth-preview", "synth-check", "synth-generate"].includes(state)) {
    view.show("compose");
    form.question.value = old.question;
    form.question.readOnly = true;
    if (state === "synth-question") return;
    if (state !== "synth-branches") form.branches.find(b => b.bid === recording.second.branch_id).check.checked = true;
    if (state !== "synth-branches" && state !== "synth-omit") form.checks[1].check.checked = false;
    if (state === "synth-check" || state === "synth-generate") form.showPreview(old.inputs);
    return;
  }
  if (lesson === "preserve") {
    const count = state === "preserve-start" ? 1 : 2;
    view.labels.history.textContent = "Saved syntheses · " + count + " · Review changes";
    if (state === "preserve-start" || state === "preserve-delete") return;
  }
  if (state === "preserve-retained") return view.show("pins");
  const later = exampleSynthesis(scene, true);
  if (state === "preserve-prepare" || state === "preserve-generate") {
    view.show("compose");
    const next = composeSynthesis(view, old);
    next.question.readOnly = true;
    if (state === "preserve-generate") next.showPreview(later.inputs);
    return;
  }
  view.show("history");
  const paired = state === "preserve-pair";
  const newer = paired || state === "preserve-compare";
  const list = newer || scene.deleted ? [later, old] : [old];
  await showHistory(view, newer ? later.version_id : old.version_id, paired ? old.version_id : "", list);
  if (state === "synth-quote") view.history.querySelector('[data-evidence="1"]').open = true;
  if (state === "synth-batch") view.history.querySelector(".batch-record").open = true;
  if (state === "preserve-archive") view.history.querySelector('[data-evidence="4"]').open = true;
}
