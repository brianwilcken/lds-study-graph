"use strict";

// The same controls and layout as a live publication, with one prerecorded example and no downloads.
function examplePublication(state) {
  const parent = byId("publication-panel");
  parent.hidden = false;
  const panel = reviewSection(parent, "Publication and export");
  if (state === "publish-start") return;
  panel.open = true;
  const body = element("div");
  panel.append(body);
  const root = recording.root, p = recording.passages[recording.seed];
  const version = {kind: "original", version_id: "example1", created: root.created_at};
  const choice = {key: "branch:", current: version.version_id, title: root.question, versions: [version]};
  const sections = {title: "Research title", question: "Research question", abstract: "Abstract",
    method: "Methodology", findings: "Synthesis findings", commentary: "Commentary", interpretations: "Interpretations",
    questions: "Open questions", notes: "Researcher notes", quotes: "Quotations", figures: "Graph illustrations",
    citations: "Citation notes", bibliography: "Bibliography", audit: "Evidence audit", models: "Model history"};
  const history = state.startsWith("publish-receipt") ?
    [{format: "docx", id: "practice", created: root.created_at}] : [];
  const view = pubBuilder(body, {items: [choice], history, sections, notes: [
    {target: {label: p.title}, versions: [{...version, text: "Compare knowledge of one thing with knowledge of all things."}]}
  ]}, "", root);
  if (state === "publish-add") return;
  const labels = ["Alma", "faith", "knowledge"];
  const graph = {nodes: labels.map((label, i) => ({label, id: i})), edges: [
    {id: 1, source: 0, target: 1, label: "discusses", evidence: [p.id]},
    {id: 2, source: 0, target: 2, label: "discusses", evidence: [p.id]}
  ]};
  const draft = pubItem(view, choice, version.version_id, {authors: ["Mara"], question: root.question, warnings: [],
    sections: ["commentary"], passages: [{...p, available: true}], model: root.model, graph});
  if (state === "publish-passages") draft.card.querySelector(".pub-excerpts").open = true;
  if (state === "publish-note") body.querySelector(".pub-notes-list").open = true;
  if (state === "publish-arrows") {
    view.sections.get("figures").checked = true;
    const figure = pubFigure(draft.card, draft, view.invalidate);
    for (const input of figure.box.querySelectorAll("input")) input.checked = true;
  }
  const ref = {number: 1, key: "BookOfMormon", note: "The Book of Mormon, Alma 32:34–38.", locator: p.title,
    version: version.version_id, first: true};
  const plan = {style: "Chicago Notes and Bibliography", works: [{key: ref.key}], citations: [ref], figures: [],
    versions: [{key: choice.key, authors: ["Mara"], version_id: version.version_id}], sections: [
      {key: "quotes", title: "Quotations", blocks: [{heading: "1. Answer · Mara", role: "Quotation · " + p.title,
        text: p.quote, citations: [1]}]},
      {key: "citations", title: "Citation notes", blocks: [{heading: "", role: "Citation 1", text: ref.note, citations: []}]}
    ]};
  if (state.startsWith("publish-receipt")) {
    const list = view.history.querySelector("details");
    list.open = true;
    if (state.endsWith("text")) {
      const saved = element("div", "", "pub-record");
      list.append(saved);
      pubPreview(saved, plan, null, [{number: 1, title: p.title, quote: p.quote}]);
      for (const d of saved.querySelectorAll("details")) d.open = true;
    }
    return;
  }
  if (!["publish-map", "publish-caption", "publish-word", "publish-zip", "publish-bib"].includes(state)) return;
  if (state === "publish-caption") {
    plan.figures = [[{source: "Alma", target: "faith", label: "discusses", references: [1]},
                     {source: "Alma", target: "knowledge", label: "discusses", references: [1]}]];
    plan.images = ["<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"2400\" height=\"628\" viewBox=\"0 0 2400 628\" font-family=\"DejaVu Sans, sans-serif\" font-size=\"49\"><rect width=\"100%\" height=\"100%\" fill=\"#fff\"/><rect x=\"36\" y=\"36\" width=\"728\" height=\"260\" rx=\"28\" fill=\"#edf5ef\" stroke=\"#235b49\" stroke-width=\"4\"/><text x=\"400\" y=\"183\" text-anchor=\"middle\" fill=\"#19382e\">Alma</text><rect x=\"1636\" y=\"36\" width=\"728\" height=\"260\" rx=\"28\" fill=\"#edf5ef\" stroke=\"#235b49\" stroke-width=\"4\"/><text x=\"2000\" y=\"183\" text-anchor=\"middle\" fill=\"#19382e\">faith</text><text x=\"1200\" y=\"119\" text-anchor=\"middle\" fill=\"#19382e\">discusses</text><text x=\"1200\" y=\"183\" text-anchor=\"middle\" fill=\"#19382e\">[1]</text><path d=\"M790 230 H1580\" stroke=\"#235b49\" stroke-width=\"9\"/><path d=\"M1610 230 l-56 -26 v52 z\" fill=\"#235b49\"/><rect x=\"36\" y=\"332\" width=\"728\" height=\"260\" rx=\"28\" fill=\"#edf5ef\" stroke=\"#235b49\" stroke-width=\"4\"/><text x=\"400\" y=\"479\" text-anchor=\"middle\" fill=\"#19382e\">Alma</text><rect x=\"1636\" y=\"332\" width=\"728\" height=\"260\" rx=\"28\" fill=\"#edf5ef\" stroke=\"#235b49\" stroke-width=\"4\"/><text x=\"2000\" y=\"479\" text-anchor=\"middle\" fill=\"#19382e\">knowledge</text><text x=\"1200\" y=\"415\" text-anchor=\"middle\" fill=\"#19382e\">discusses</text><text x=\"1200\" y=\"479\" text-anchor=\"middle\" fill=\"#19382e\">[1]</text><path d=\"M790 526 H1580\" stroke=\"#235b49\" stroke-width=\"9\"/><path d=\"M1610 526 l-56 -26 v52 z\" fill=\"#235b49\"/></svg>"];
    plan.sections.unshift({key: "figures", title: "Graph illustrations",
      blocks: [{heading: "1. Answer · Mara", role: "Illustration", text: "Figure 1", figure: 1, citations: [1]}]});
  }
  const preview = body.querySelector(".pub-preview");
  pubPreview(preview, plan, () => {});
  if (state === "publish-map") for (const d of preview.querySelectorAll("details")) d.open = true;
}
