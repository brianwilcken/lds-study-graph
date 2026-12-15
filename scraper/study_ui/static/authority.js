"use strict";

const authorityModes = {trace: "Inspect sources", historical: "As of a historical date", current: "Current guidance"};

function hpLink(box, title, url) {
  if (!url?.startsWith("https://") || demonstration) return;
  const a = element("a", title);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  box.append(" ", a);
}

function hpFields(box, row, fields) {
  for (const key of fields) {
    const value = row[key];
    if (value == null || value === "") continue;
    const label = key.replaceAll("_", " ");
    box.append(element("p", label[0].toUpperCase() + label.slice(1) + " · " +
      (typeof value === "object" ? JSON.stringify(value) : value), "passage-meta"));
  }
}

function hpOffice(box, term, roster) {
  const detail = reviewSection(box, [term.status, term.office, term.body].filter(Boolean).join(" · "));
  for (const side of ["begin", "end"]) {
    const edge = term[side];
    for (const item of edge?.records || edge || []) {
      const source = roster.sources[item.source];
      const line = element("p", (side === "begin" ? "From " : "Until ") + item.date + (source.official ? " · Official" : ""));
      hpLink(line, source.title, source.url);
      detail.append(line);
    }
    const decision = term.resolutions?.[side] || edge?.resolution;
    if (decision) detail.append(element("p", "Resolved to " + decision.date + " · " + decision.reason));
    else if (edge?.reason) detail.append(element("p", edge.reason));
  }
  if (term.uncertain?.length) detail.append(element("p", "Uncertain " + term.uncertain.join(" and "), "hp-warning"));
  for (const m of term.milestones || []) {
    const line = element("p", m.event + " · " + m.date);
    const source = roster.sources[m.source];
    hpLink(line, source.title, source.url);
    detail.append(line);
  }
  hpFields(detail, term, ["through", "entered"]);
  return detail;
}

function hpRoster(box, roster) {
  const panel = reviewSection(box, "Leadership registry · " + roster.version);
  panel.className = "hp-roster";
  panel.append(element("p", [roster.coverage].flat().join(" ")), element("p", "Last checked " + roster.verified + " · " + roster.reviewer));
  hpFields(panel, roster, ["entered"]);
  for (const q of roster.review_queue) {
    const term = roster.terms[q.term];
    const issue = reviewSection(panel, "Needs human review · " + (roster.people[term.person]?.[0] || term.body) + " · " + q.boundary);
    hpOffice(issue, term, roster);
  }
  const label = element("label", "Find a person, office or body ");
  const search = element("input");
  search.type = "text";
  label.append(search);
  const list = element("div");
  panel.append(label, list);
  search.oninput = () => {
    const match = text => text.toLowerCase().includes(search.value.toLowerCase().trim());
    list.replaceChildren();
    for (const observation of roster.observations) {
      const names = observation.members.map(k => roster.people[k][0]).join(", ");
      if (!match(observation.body + " " + names)) continue;
      const section = reviewSection(list, observation.date + " snapshot · " + observation.body);
      section.append(element("p", names));
      const source = roster.sources[observation.source];
      hpLink(section, source.title, source.url);
    }
    for (const term of roster.terms) {
      const names = roster.people[term.person]?.join(" / ") || "Presiding body";
      if (!match([names, term.office, term.body].join(" "))) continue;
      hpOffice(list, {...term, status: names + " · " + term.begin[0].date}, roster);
    }
    if (!list.childElementCount) list.append(element("p", "No record in this release."));
  };
  panel.ontoggle = () => { if (panel.open && !list.childElementCount) search.oninput(); };
}

function hpCapacity(box, row, roster) {
  const name = roster.people[row.person]?.[0];
  box.append(element("p", [name || row.reader || row.byline || "Speaker unknown", row.date || "Date unknown",
    !row.offices?.length && "Office unknown", "Presiding body · " + (row.presiding || "unknown")].filter(Boolean).join(" · ")));
  for (const term of [...(row.offices || []), ...(row.presiding_records || [])]) hpOffice(box, term, roster);
}

function hpResult(box, data, current) {
  const roster = data.registry;
  const entries = new Map();
  const titles = new Map(data.records.map(r => [r.number, r.title]));
  const cite = (parent, numbers) => {
    for (const n of numbers.filter(Boolean)) {
      const button = element("button", "[" + n + "]", "hp-reference");
      button.type = "button";
      button.setAttribute("aria-label", "Open statement " + n);
      button.onclick = () => {
        const target = entries.get(n);
        if (!target) return;
        target.open = true;
        peerFocus(target);
      };
      parent.append(citationTooltip(button, titles.get(n)));
    }
  };
  box.replaceChildren(element("h3", [authorityModes[data.mode], data.as_of, peerDate(data.created)].filter(Boolean).join(" · ")),
    element("p", data.question), element("p", "Registry " + roster.version + " · Checked " + roster.verified +
      " · Research revision " + data.revision.slice(0, 8), "passage-meta"));
  if (data.enabled === false) box.append(element("p", "Source inspection only. Verification was pending when this record was saved.", "hp-warning"));
  if (current && (current.version !== roster.version || current.revision !== data.revision)) {
    box.append(element("p", "Earlier version. Run the assessment again to use the open research and latest registry.", "hp-warning"));
  }
  box.append(element("p", "Public collections for supporting references · " + (data.scope.map(key => collectionNames[key] || key).join(", ") || "None"), "passage-meta"));
  const audit = reviewSection(box, "Assessment record");
  hpFields(audit, data, ["id", "revision", "enabled", "today", "digest", "model", "status"]);
  hpFields(audit, roster, ["coverage", "reviewer", "entered"]);
  const gaps = data.traces.filter(t => !t.statements.length).length;
  if (gaps) box.append(element("p", gaps + " of " + data.traces.length +
    " excerpts have no verified statement. Check the source trail before drawing conclusions.", "hp-warning"));
  if (!data.traces.length) box.append(element("p", "No included passages to inspect."));
  for (const check of data.checks) {
    const section = element("div", "", "peer-item hp-check");
    section.append(element("strong", check.point + " · Search after " + check.after + " · " + check.status));
    cite(section, check.matches);
    if (check.warning) section.append(element("p", check.warning, "hp-warning"));
    hpFields(section, check, ["query", "collections", "semantic_hits", "unreviewed", "failure"]);
    for (const lead of check.leads || []) {
      const row = reviewSection(section, "Unverified lead · " + lead.title);
      row.append(element("blockquote", lead.quote));
      hpFields(row, lead, ["byline", "date", "chunk_id"]);
      hpLink(row, "Open source", lead.url);
    }
    box.append(section);
  }
  function findings(label, items) {
    if (!items?.length) return;
    box.append(element("h3", label));
    for (const f of items) {
      const p = element("p", [f.point || f.kind, f.text].filter(Boolean).join(" · "), "hp-reasons");
      cite(p, f.citations);
      box.append(p);
    }
  }
  findings("Policy comparisons", data.findings);
  if (data.analysis) {
    findings("Generated analysis · " + data.model, data.analysis.findings);
    if (data.status !== "complete") box.append(element("p", data.analysis.error || "Incomplete analysis", "hp-warning"));
    hpFields(audit, data.analysis, ["batches"]);
  }
  box.append(element("h3", "Statements · " + data.records.length));
  for (const r of data.records) {
    const proof = {issuance: "Issuing statement", authorization: "Evidence of authorization"};
    const label = r.eligible ? proof[r.kind] || r.authority : "Excluded from analysis";
    const panel = reviewSection(box, "[" + r.number + "] " + r.title + " · " + label);
    panel.className = "hp-entry";
    entries.set(r.number, panel);
    panel.append(element("blockquote", r.text));
    hpLink(panel, "Open source", r.locator);
    hpLink(panel, "Original record", r.original);
    hpCapacity(panel, r, roster);
    hpFields(panel, r, ["additional", "reader", "kind", "point", "stance", "assignment", "counselors", "endorsement"]);
    if (r.bodies?.length) panel.append(element("p", "Issued by " + r.bodies.join(" and ")));
    if (r.covers?.length) {
      const references = element("p", "Covered statements in this assessment ");
      cite(references, data.records.filter(other => other.authorization_number === r.number).map(other => other.number));
      if (references.childElementCount) panel.append(references);
    }
    if (r.represented.length) panel.append(element("p", "Representing " + r.represented.join(" and ")));
    for (const reason of r.reasons) panel.append(element("p", reason, "hp-reasons"));
    for (const [name, n] of [["Authorization", r.authorization_number], ["Qualification", r.qualification_number]]) {
      if (n) {
        const line = element("p", name);
        cite(line, [n]);
        panel.append(line);
      }
    }
    for (const l of r.links) {
      const line = element("p", l.interpretation || l.relation + (l.verified ? "" : " · unverified within scope"));
      cite(line, [l.number]);
      panel.append(line);
    }
    hpFields(panel, r, ["event", "place", "audience", "format", "witness", "recorded", "publication", "compiler", "edition"]);
    hpFields(reviewSection(panel, "Attribution and source coordinates"), r,
      ["id", "passage", "byline", "person", "review", "method", "confidence", "collection", "chunk_id", "start", "end", "revision", "sha256"]);
  }
  box.append(element("h3", "Source trail · " + data.traces.length));
  for (const t of data.traces) {
    const line = reviewSection(box, t.title + " · " + (t.statements.length ? "View attribution" : "Unverified"));
    line.className = "hp-trace";
    cite(line, t.statements);
    line.append(element("p", "Byline · " + (t.byline || "Unknown") + " · Identity " + t.identity +
      ". An office match alone cannot establish who made or authorized a statement."));
    hpCapacity(line, t, roster);
    if (t.candidate) {
      line.append(element("blockquote", t.candidate.span, "hp-source"));
      hpLink(line, "Open heading", t.candidate.locator);
      hpFields(line, t.candidate, Object.keys(t.candidate).filter(k => !["span", "locator"].includes(k)));
    }
    hpFields(line, t.source, Object.keys(t.source));
  }
}

function hpForm(panel, catalog, run) {
  const controls = element("div", "", "hp-controls");
  const field = (name, tag) => {
    const label = element("label", name);
    const input = element(tag);
    label.append(input);
    controls.append(label);
    return input;
  };
  const mode = field("Approach", "select");
  for (const [key, title] of Object.entries(authorityModes)) {
    if (key === "trace" || catalog.enabled) mode.add(new Option(title, key));
  }
  const cutoff = field("Through", "input");
  cutoff.type = "text";
  cutoff.placeholder = "YYYY, YYYY-MM or YYYY-MM-DD";
  const model = field("Optional analysis", "select");
  model.add(new Option("Evidence only", ""));
  for (const option of byId("ask-model").options) model.add(new Option(option.text, option.value));
  const help = element("p", "", "passage-meta hp-help");
  const submit = peerAction("Save assessment", async () => {
    const args = {mode: mode.value};
    if (mode.value === "historical") args.as_of = cutoff.value.trim();
    if (mode.value !== "trace" && model.value) args.model = model.value;
    submit.textContent = "Assessing…";
    try { await run(args); } finally { submit.textContent = "Save assessment"; }
  }, true);
  mode.onchange = () => {
    cutoff.parentElement.hidden = mode.value !== "historical";
    model.parentElement.hidden = mode.value === "trace";
    help.textContent = {
      trace: "Check bylines, dates and verified wording without generating an interpretation.",
      historical: "Use the end of the period. Later eyewitness records are labeled separately. No search for current guidance.",
      current: "Check for later guidance within scope when the latest verified presidential teaching on a point is over 50 years old."
    }[mode.value];
  };
  mode.onchange();
  controls.append(submit);
  panel.append(controls, help);
  return controls;
}

function authorityPanel(parent, session, saved) {
  parent.replaceChildren();
  parent.hidden = !saved && (!session.revision_id || session.pruned_by || session.settings?.fork_container ||
    ["running", "pending"].includes(session.status));
  if (parent.hidden) return;
  const panel = reviewSection(parent, "Historical provenance and authority");
  const url = "/api/research/" + session.session_id + "/authority";
  const input = saved ? {revision: saved.version_id, synthesis: true} :
    {revision: session.revision_id, branch_id: session.branch_id || undefined};
  const key = saved ? "synthesis:" + saved.series_id : session.branch_id || "";
  const body = element("div");
  panel.append(body);
  panel.ontoggle = async () => {
    if (!panel.open || body.childElementCount) return;
    body.textContent = "Opening registry…";
    try {
      const catalog = await request(url + "?branch_id=" + encodeURIComponent(key));
      body.replaceChildren(element("p", "Assess the included evidence in this version. Saved assessments are private. They leave the original research unchanged."),
        element("p", [catalog.coverage].flat().join(" "), "passage-meta"));
      if (!catalog.enabled) body.append(element("p", "Verification pending. Only source inspection is available.", "hp-warning"));
      const result = element("div", "", "hp-result");
      const history = element("div", "", "hp-history");
      let generation = 0;
      const show = data => {
        hpResult(result, data, {...input, version: catalog.version});
        peerFocus(result);
      };
      const list = () => {
        history.replaceChildren();
        if (!catalog.history.length) return;
        const section = reviewSection(history, "Saved assessments · " + catalog.history.length);
        for (const prior of catalog.history) {
          const label = [peerDate(prior.created), authorityModes[prior.mode], prior.as_of, prior.registry,
            prior.revision.slice(0, 8)].filter(Boolean).join(" · ");
          section.append(peerAction(label, async () => {
            const requestId = ++generation;
            const data = await request(url + "?assessment=" + prior.id);
            if (generation === requestId) show(data);
          }));
        }
      };
      hpForm(body, catalog, async args => {
        const requestId = ++generation;
        const data = await request(url, {...input, ...args});
        catalog.history.unshift({...data, registry: data.registry.version});
        list();
        if (generation === requestId) show(data);
      });
      body.append(history, result);
      list();
      hpRoster(body, catalog);
    } catch (error) {
      body.textContent = error.message;
    }
  };
}
