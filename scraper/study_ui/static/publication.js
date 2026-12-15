"use strict";

function pubField(parent, title, tag) {
  const label = element("label", title);
  const input = element(tag);
  if (tag === "input") input.type = "text";
  label.append(input);
  parent.append(label);
  return input;
}

function pubFigure(parent, draft, invalidate) {
  const graph = draft.item.graph;
  const box = element("fieldset", "", "pub-figure");
  box.append(element("legend", "Figure"), element("p", "Choose endpoints or select an arrow to include its endpoints. Each arrow needs all its supporting excerpts."));
  const nodes = new Map();
  const labels = new Map(graph.nodes.map(n => [n.id, n.label]));
  const nodeList = element("div", "", "pub-grid");
  const edges = new Map();
  box.append(element("strong", "Nodes"), nodeList, element("strong", "Directed relationships"));
  for (const n of graph.nodes) {
    const label = reviewCheck(n.label + " · " + (n.type || "Entity"));
    nodeList.append(label);
    nodes.set(n.id, label.firstChild);
    label.firstChild.onchange = () => {
      for (const e of graph.edges) {
        if (!nodes.get(e.source).checked || !nodes.get(e.target).checked) edges.get(e.id).checked = false;
      }
    };
  }
  for (const edge of graph.edges) {
    const ids = edge.evidence.map(pid => draft.checks.get(pid));
    if (ids.some(check => !check)) continue;
    const label = reviewCheck(labels.get(edge.source) + " → " + edge.label + " → " + labels.get(edge.target) +
      " · Evidence " + edge.evidence.map(id => draft.positions.get(id)).join(", "));
    edges.set(edge.id, label.firstChild);
    label.firstChild.onchange = () => {
      if (label.firstChild.checked) {
        nodes.get(edge.source).checked = nodes.get(edge.target).checked = true;
        if (ids.some(check => !check.checked)) {
          status.textContent = "Some supporting excerpts are unchecked. Review the evidence numbers before previewing.";
        }
      }
    };
    box.append(label);
  }
  const status = element("p", "", "manual-status");
  const selected = map => Array.from(map).filter(([, input]) => input.checked).map(([key]) => key);
  const figure = {box, value: () => ({nodes: selected(nodes), edges: selected(edges)})};
  box.append(status, peerAction("Remove figure", () => {
    draft.figures.splice(draft.figures.indexOf(figure), 1);
    box.remove();
    invalidate();
  }));
  draft.figures.push(figure);
  parent.append(box);
  return figure;
}

function pubItem(view, choice, version, item) {
  const card = element("article", "", "peer-item pub-item");
  const draft = {item, choice, version, card, checks: new Map(), positions: new Map(), figures: []};
  const label = element("strong");
  card.append(label, element("p", item.question), element("p", item.authors.join(", ") + " · " + version, "passage-meta"));
  for (const warning of item.warnings) card.append(element("p", warning, "manual-status"));
  const tools = element("div", "", "book-tools");
  card.append(tools);
  const move = by => {
    const index = view.drafts.indexOf(draft);
    view.drafts.splice(index, 1);
    if (by) view.drafts.splice(index + by, 0, draft);
    else card.remove();
    view.order();
    if (!by && draft.figures.length) view.updateFigures();
    else view.invalidate();
  };
  const up = peerAction("Move up", () => move(-1));
  const down = peerAction("Move down", () => move(1));
  tools.append(up, down, peerAction("Remove version", () => move(0)));
  draft.position = (i, count) => {
    label.textContent = (i + 1) + ". " + pubKind(choice.key) + " · " + item.passages.length + " excerpts";
    up.hidden = i === 0;
    down.hidden = i === count - 1;
  };
  if (item.passages.length) {
    const excerpts = reviewSection(card, "Choose excerpts");
    excerpts.className = "pub-excerpts";
    for (const enabled of [true, false]) {
      excerpts.append(peerAction(enabled ? "Include all" : "Clear all", () => {
        for (const input of draft.checks.values()) input.checked = enabled;
        view.invalidate();
      }));
    }
    item.passages.forEach((passage, i) => {
      const row = element("div", "", "pub-excerpt");
      const check = reviewCheck((i+1) + ". " + passage.title + (passage.available ? "" : " · Saved quotation only"), true);
      draft.checks.set(passage.id, check.firstChild);
      draft.positions.set(passage.id, i+1);
      row.append(check);
      reviewSection(row, "Read excerpt").append(element("blockquote", passage.quote));
      excerpts.append(row);
    });
  }
  if (item.graph.edges.length) {
    const figures = element("div");
    const add = peerAction("Add graph figure", () => {
      view.sections.get("figures").checked = true;
      pubFigure(figures, draft, view.updateFigures);
      view.invalidate();
    });
    add.classList.add("pub-add-figure");
    card.append(figures, add);
  }
  view.drafts.push(draft);
  view.order();
  view.invalidate();
  return draft;
}

function pubKind(key) {
  return key === "branch:" ? "Original Ask" : key.startsWith("branch:") ? "Branch" :
    key.startsWith("synthesis:") ? "Synthesis" : "Assessment";
}

function pubSelection(view) {
  const sections = Array.from(view.sections).filter(([, box]) => box.checked).map(([key]) => key);
  if (!view.drafts.length) throw new Error("Add a saved version to the publication.");
  if (!sections.length) throw new Error("Choose a section.");
  const notes = view.notes.filter(n => n.include.checked).map(n => n.picker.value);
  if (sections.includes("notes") && !notes.length) throw new Error("Select the exact private note versions to publish.");
  const selections = view.drafts.map(d => {
    const passages = Array.from(d.checks).filter(([, check]) => check.checked).map(([id]) => id);
    const figures = sections.includes("figures") ? d.figures.map(f => f.value()) : [];
    if (figures.some(f => !f.edges.length)) throw new Error("Select an arrow for each figure or remove the empty figure.");
    return {key: d.choice.key, version_id: d.version, passages, figures};
  });
  return {title: sections.includes("title") ? view.title.value : "", selections, sections,
    notes: sections.includes("notes") ? notes : []};
}

function pubPreview(box, result, save, retained) {
  const notes = result.sections.some(s => s.key === "citations");
  const refs = new Map();
  const titles = new Map(result.works.map(work => [work.key, work.title]));
  box.replaceChildren(element("h3", save ? "Publication preview" : "Export record"),
    element("p", result.style + " · " + result.citations.length +
      (result.citations.length === 1 ? " citation · " : " citations · ") + result.works.length +
      (result.works.length === 1 ? " work" : " works"), "passage-meta"));
  for (const warning of result.warnings || []) box.append(element("p", warning, "pub-warning"));
  const editions = reviewSection(box, "Versions and citation mapping");
  for (const version of result.versions) {
    editions.append(element("p", pubKind(version.key) + " · " + version.version_id + " · " + version.authors.join(", ")));
  }
  for (const id of result.notes || []) editions.append(element("p", "Note version · " + id));
  for (const ref of result.citations) {
    const row = reviewSection(editions, "[" + ref.number + "] " + ref.locator + " · " + (ref.first ? "Full note" : "Short note"));
    row.append(element("p", ref.note), element("p", "Work " + ref.key + " · Version " + ref.version, "passage-meta"));
    if (ref.url) hpLink(row, "Original source", ref.url);
    const saved = retained?.find(r => r.number === ref.number);
    if (saved) row.append(element("blockquote", saved.quote), element("p",
      [saved.title, saved.revision, saved.chunk, saved.sha256].filter(Boolean).join(" · "), "passage-meta"));
    refs.set(ref.number, {row, title: titles.get(ref.key) || saved?.title || ref.locator});
  }
  const page = element("article", "", "pub-paper");
  box.append(page);
  for (const section of result.sections) {
    if (section.key !== "title") page.append(element("h3", section.title));
    let prior = "";
    for (const b of section.blocks) {
      if (b.heading && prior !== b.heading) page.append(element("h4", b.heading));
      prior = b.heading;
      const line = element("div", "", "pub-line pub-" + section.key);
      if (!["title", "bibliography", "question", "method"].includes(section.key)) line.append(element("strong", b.role));
      if (b.figure && result.images) {
        const image = element("img");
        image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(result.images[b.figure-1]);
        image.alt = result.figures[b.figure-1].map(e => e.source + " " + e.label + " " + e.target).join(". ");
        line.append(image);
        const description = reviewSection(line, "Read relationships");
        for (const e of result.figures[b.figure-1]) {
          description.append(element("p", e.source + " → " + e.label + " → " + e.target +
            " " + e.references.map(n => "[" + n + "]").join(" ")));
        }
      }
      const p = element(section.key === "quotes" ? "blockquote" : "p", b.text);
      line.append(p);
      if (b.url) hpLink(line, "Open source", b.url);
      if (notes) for (const n of b.citations) {
        const ref = refs.get(n);
        if (!ref) continue;
        const button = element("button", "[" + n + "]", "pub-ref");
        button.type = "button";
        button.onclick = () => {
          editions.open = true;
          ref.row.open = true;
          peerFocus(ref.row);
        };
        p.append(" ", citationTooltip(button, ref.title));
      }
      page.append(line);
    }
  }
  if (!save) return;
  const downloads = element("div", "", "book-tools pub-downloads");
  function add(label, format, figure) {
    const button = peerAction(label, async () => {
      button.textContent = "Preparing…";
      try { await save(format, figure); } finally { button.textContent = label; }
    }, format === "docx");
    button.dataset.format = format;
    downloads.append(button);
  }
  add("Word manuscript", "docx");
  add("PDF", "pdf");
  add("Markdown ZIP", "zip");
  if (result.works.length) add("BibTeX", "bib");
  result.figures.forEach((_, i) => {
    add("Figure " + (i+1) + " PNG", "png", i+1);
    add("Figure " + (i+1) + " SVG", "svg", i+1);
  });
  box.append(element("p", "Each download saves a private record of the selected material and cited excerpts. Complete your manuscript and any reference corrections in your editor.", "passage-meta"), downloads);
}

function pubHistory(view, history) {
  view.history.replaceChildren();
  if (!history.length) return;
  const records = reviewSection(view.history, "Export history · " + history.length);
  for (const row of history) {
    const open = peerAction(peerDate(row.created) + " · " + row.format.toUpperCase() + " · " + row.id.slice(0, 8), async () => {
      const record = await request(view.url + "?record=" + row.id);
      const box = element("div", "", "pub-record");
      const data = record.publication;
      pubPreview(box, data, null, record.retained);
      for (const lines of data.figures || []) {
        for (const edge of lines) box.append(element("p", edge.source + " → " + edge.label + " → " + edge.target +
          " · " + edge.references.map(n => "[" + n + "]").join(" ")));
      }
      box.prepend(element("p", peerDate(record.created) + " · " + record.format.toUpperCase() + " · SHA-256 " + record.digest, "passage-meta"));
      records.querySelector(".pub-record")?.remove();
      records.append(box);
      peerFocus(box);
    });
    records.append(open);
  }
}

function pubBuilder(body, catalog, url, session) {
  const versions = element("div", "", "pub-versions");
  const history = element("div", "", "pub-history");
  const result = element("div", "", "pub-preview");
  let epoch = 0;
  const view = {url, history, drafts: [], notes: [], sections: new Map(),
    updateFigures() {
      if (!view.drafts.some(d => d.figures.length)) view.sections.get("figures").checked = false;
      view.invalidate();
    },
    invalidate() {
      epoch++;
      result.replaceChildren();
      const drafts = view.drafts;
      const availability = new Set(drafts.flatMap(d => d.item.sections));
      if (availability.size) availability.add("abstract");
      if (drafts.some(d => d.item.model)) availability.add("models");
      if (drafts.some(d => d.item.graph.edges.length)) availability.add("figures");
      for (const key of ["abstract", "findings", "commentary", "interpretations", "questions", "models", "figures"]) {
        const input = view.sections.get(key);
        input.disabled = !availability.has(key);
        if (input.disabled) input.checked = false;
      }
    },
    order() {
      view.drafts.forEach((d, i) => { d.position(i, view.drafts.length); versions.append(d.card); });
    }};
  body.replaceChildren(element("p", "Choose saved versions in reading order. Only the excerpts and sections you include can enter the publication."), history);
  pubHistory(view, catalog.history);
  if (!catalog.items.length) {
    body.append(element("p", "Finish or restore research to prepare a new publication."));
    return view;
  }
  const controls = element("div", "", "pub-tools");
  const picker = pubField(controls, "Saved research", "select");
  const version = pubField(controls, "Version", "select");
  catalog.items.forEach((item, i) => {
    picker.add(new Option(pubKind(item.key) + " · " + item.title, i));
    if (item.current === session.revision_id) picker.value = String(i);
  });
  picker.onchange = () => {
    const entry = catalog.items[Number(picker.value)];
    version.replaceChildren();
    for (const v of entry.versions) {
      version.add(new Option([v.kind, v.version_id.slice(0, 8), peerDate(v.created)].join(" · "), v.version_id));
    }
    version.value = entry.current;
    if (version.selectedIndex < 0) version.selectedIndex = 0;
  };
  picker.onchange();
  const add = peerAction("Add version", async () => {
    const choice = catalog.items[Number(picker.value)], id = version.value;
    if (view.drafts.some(d => d.version === id)) throw new Error("This version is already included.");
    const item = await request(url + "/item?" + new URLSearchParams({key: choice.key, version_id: id}));
    pubItem(view, choice, id, item);
    for (const key of item.sections) if (!view.sections.get(key).dataset.changed) view.sections.get(key).checked = true;
  });
  add.classList.add("pub-add");
  controls.append(add);
  const form = element("div");
  const parts = element("fieldset");
  parts.append(element("legend", "Publication sections"));
  const grid = element("div", "", "pub-grid pub-sections");
  parts.append(grid);
  for (const [key, label] of Object.entries(catalog.sections)) {
    const row = reviewCheck(label, ["title", "question", "quotes", "citations", "bibliography"].includes(key));
    const input = row.firstChild;
    input.dataset.part = key;
    input.onchange = () => { input.dataset.changed = "yes"; };
    if (key === "notes" && !catalog.notes.length) input.disabled = true;
    view.sections.set(key, input);
    grid.append(row);
  }
  view.title = pubField(parts, "Research title", "input");
  view.title.placeholder = "Leave blank to use the first selected question";
  view.title.maxLength = 240;
  parts.append(element("p", "Abstract uses the first supported paragraph from each selection. Citation notes become native Word footnotes. With notes off, figure captions retain their locators.", "passage-meta"));
  if (catalog.notes.length) {
    const list = reviewSection(parts, "Choose private note versions");
    list.className = "pub-notes-list";
    list.append(element("p", "Supplying a note to a model does not select it here. Check each version you intend to publish."));
    for (const n of catalog.notes) {
      const row = reviewCheck(n.target.label);
      const picker = element("select");
      picker.setAttribute("aria-label", "Note version for " + n.target.label);
      for (const v of n.versions) picker.add(new Option(peerDate(v.created) + " · " + v.version_id.slice(0,8), v.version_id));
      const text = element("blockquote", n.versions[0].text);
      picker.onchange = () => { text.textContent = n.versions[picker.selectedIndex].text; };
      view.notes.push({include: row.firstChild, picker});
      row.firstChild.onchange = () => { view.sections.get("notes").checked = view.notes.some(n => n.include.checked); };
      list.append(row, picker, text);
    }
    view.sections.get("notes").onchange = e => { if (e.target.checked) list.open = true; };
  }
  const preview = peerAction("Preview publication", async () => {
    const requestId = ++epoch;
    result.replaceChildren();
    const data = pubSelection(view);
    const plan = await request(url + "/preview", data);
    if (requestId !== epoch) return;
    pubPreview(result, plan, async (format, figure) => {
      const response = await send(url + "/download", {...data, fingerprint: plan.fingerprint, format, figure});
      const href = URL.createObjectURL(await response.blob());
      const a = element("a");
      a.download = "ponder-" + (figure ? "figure-" + figure : "research") + "." + format;
      a.href = href;
      a.click();
      setTimeout(() => URL.revokeObjectURL(href), 30000);
      pubHistory(view, (await request(url)).history);
    });
    peerFocus(result);
  }, true);
  preview.classList.add("pub-show");
  form.append(versions, parts);
  form.oninput = view.invalidate;
  body.append(controls, form, preview, result);
  view.invalidate();
  return view;
}

function publicationPanel(session) {
  const parent = byId("publication-panel");
  parent.hidden = false;
  parent.replaceChildren();
  const panel = reviewSection(parent, "Publication and export");
  const body = element("div");
  panel.append(body);
  const url = "/api/research/" + session.session_id + "/publication";
  panel.ontoggle = async () => {
    if (!panel.open || body.childElementCount) return;
    body.textContent = "Loading saved versions…";
    try { pubBuilder(body, await request(url), url, session); }
    catch (error) { body.textContent = error.message; }
  };
}
