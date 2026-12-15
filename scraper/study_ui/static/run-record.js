"use strict";

// This view uses only the owner's saved revision. No live corpus or model requests.
function renderRunRecord(session, numbers) {
  const panel = byId("run-record");
  const body = byId("run-body");
  const record = session.run_record;
  const passages = session.result?.passages.filter(p => p.origin !== "semantic") || [];
  panel.open = !session.result;
  body.replaceChildren();
  if (!record) {
    body.append(element("p", "This search predates run records. Its original evidence and citations are unchanged."));
    return;
  }
  const steps = record.operations;
  const answer = steps.find((op) => op.kind === "commentary");
  const graph = session.result?.graph;
  const edges = new Map(graph?.edges.map((e) => [e.id, e]));
  const nodes = new Map(graph?.nodes.map((n) => [n.id, n]));
  const date = (time) => time ? new Date(time).toLocaleString() : "In progress";
  const names = (list) => list.map((id) => session.settings.import_titles?.[id] || collectionNames[id] || id).join(", ");
  const passageList = (ids) => ids.map((id) => numbers.has(id) ? "#" + numbers.get(id) : id).join(", ");
  const outcome = (value) => ({
    no_results: "No matches", no_answer: "No answer", deadline: "Time limit", complete: "Complete",
    output_limit: "Output limit reached", unfinished_sentence: "Incomplete sentence",
    no_continuation: "No additional cited paragraphs",
  })[value] || value[0].toUpperCase() + value.slice(1);
  const decisions = {
    omitted: "Unselected · no reason given", retained: "Retained", branch_limit: "Outside the branch limit",
    duplicate: "Duplicate", candidate_limit: "Candidate limit", passage_limit: "Passage limit",
  };

  function fields(parent, rows) {
    const list = element("dl");
    for (const [label, value] of rows) {
      if (value !== undefined && value !== null && value !== "") {
        list.append(element("dt", label), element("dd", String(value)));
      }
    }
    parent.append(list);
  }

  function action(label, click) {
    const button = element("button", label, "button compact quiet");
    button.type = "button";
    button.onclick = click;
    return button;
  }

  function route(path) {
    let node = edges.get(path[0])?.source;
    const labels = [nodes.get(node)?.label || "Unknown passage"];
    for (const key of path) {
      const edge = edges.get(key);
      if (!edge) return "Incomplete saved path";
      const forward = edge.source === node;
      node = forward ? edge.target : edge.source;
      labels.push((forward ? " → " : " ← ") + edge.label + (forward ? " → " : " ← "), nodes.get(node)?.label || node);
    }
    return labels.join("");
  }

  function trace(pid, container) {
    container.replaceChildren();
    const lines = element("ol");
    const rank = steps[0].passage_ids?.indexOf(pid) ?? -1;
    const add = (text) => lines.append(element("li", text));
    if (rank >= 0) add(`Search match ${rank + 1} for the original question.`);
    for (const op of steps.filter((step) => step.kind === "graph")) {
      const routes = new Set();
      for (const link of op.links || []) {
        for (const path of link.paths) {
          const seed = edges.get(path[0])?.evidence.includes(pid);
          if (seed || link.passage_ids.includes(pid)) {
            const supporting = passageList(link.passage_ids);
            routes.add(route(path) + (supporting ? " · " + supporting : ""));
          }
        }
      }
      for (const path of routes) add(`Hop ${op.hop} · ${path}`);
      const batches = op.batches.filter((batch) => batch.outcome === "complete" &&
        (op.known_ids.includes(pid) || batch.candidates.some((c) => c.evidence.some((e) => e.passage_id === pid))));
      if (batches.length) {
        const label = batches.length === 1 ? "batch" : "batches";
        add(`Hop ${op.hop} · Ranking input in ${label} ${batches.map((b) => b.number).join(", ")}.`);
      }
    }
    const index = answer?.evidence_ids.indexOf(pid) ?? -1;
    const cited = answer?.citations.filter((item) => item.passage_ids.includes(pid)) || [];
    if (index >= 0) {
      const size = answer.excerpt_lengths?.[index];
      add(`Commentary input ${index + 1} · ${answer.model}` + (size ? ` · ${size} excerpt characters` : ""));
      if (!cited.length) add("Exposure only. No saved paragraph cites this passage. Its influence is unknown.");
    } else {
      add("No confirmed commentary input for this passage.");
    }
    const target = byId("saved-passage-" + pid);
    const jump = action("Go to passage " + numbers.get(pid), () => target.focus());
    container.append(lines, citationTooltip(jump, target.dataset.citationTitle));
    for (const row of cited) {
      container.append(action("Cited in paragraph " + row.paragraph, () => {
        byId("saved-paragraphs").children[row.paragraph - 1]?.focus();
      }));
    }
  }

  if (passages.length) {
    const label = element("label", "Trace a passage", "field-label");
    label.htmlFor = "trace-passage";
    const picker = element("select");
    picker.id = label.htmlFor;
    const output = element("div", "", "trace-output");
    output.setAttribute("aria-live", "polite");
    for (const p of passages) {
      picker.append(new Option(`${numbers.get(p.id)} · ${p.title}`, p.id));
      byId("saved-passage-" + p.id).append(action("Trace passage", () => {
        panel.open = true;
        picker.value = p.id;
        picker.onchange();
        picker.focus();
        panel.scrollIntoView({ block: "start" });
      }));
    }
    const cited = new Set(answer?.citations.flatMap((row) => row.passage_ids));
    const preferred = passages.find((p) => p.origin === "graph" && cited.has(p.id)) || passages.find((p) => cited.has(p.id));
    if (preferred) picker.value = preferred.id;
    picker.onchange = () => trace(picker.value, output);
    body.append(label, picker, output);
    picker.onchange();
  }

  function operation(op, name) {
    const details = element("details", "", "run-step");
    const summary = element("summary", name + " · " + outcome(op.outcome));
    details.append(summary);
    const rows = [
      ["Operation ID", op.operation_id], ["Started", date(op.started_at)], ["Ended", date(op.ended_at)],
      ["Model", op.model], ["Input SHA-256", op.input_version], ["Output SHA-256", op.output_version],
    ];
    for (const [key, value] of Object.entries(op.settings)) {
      const label = ({
        num_ctx: "Context window (tokens)", num_predict: "Output limit (tokens)", context_chars: "Characters per context passage",
        ranking_seconds: "Ranking budget (seconds)", max_picks: "Selection limit", time_limit_seconds: "Time limit (seconds)",
      })[key] || key[0].toUpperCase() + key.slice(1).replaceAll("_", " ");
      rows.push([label, Array.isArray(value) ? names(value) : value]);
    }
    if (op.passage_ids) rows.push(["Saved passages", passageList(op.passage_ids)]);
    if (op.seed_ids) rows.push(["Starting points", op.seed_ids.join(", ")]);
    if (op.batches?.length) rows.push(["Planned ranking context", passageList(op.known_ids)]);
    if (op.evidence_ids) rows.push(["Commentary inputs", passageList(op.evidence_ids) || "None confirmed"]);
    if (op.relationship_ids) rows.push(["Relationships supplied", op.relationship_ids.join(", ")]);
    for (const [index, attempt] of (op.attempts || []).entries()) {
      const state = attempt.outcome ? outcome(attempt.outcome) : attempt.received ? "Response received" : "Unconfirmed";
      rows.push([attempt.continuation ? "Continuation" : "Attempt " + (index + 1), [date(attempt.started_at), state].join(" · ")],
        ["Requested context", attempt.settings?.num_ctx],
        ["Input tokens", attempt.input_tokens], ["Output tokens", attempt.output_tokens],
        ["Stop reason", attempt.done_reason],
        ["Prompt SHA-256", attempt.prompt_version]);
    }
    fields(details, rows);
    if (op.notice) details.append(element("p", op.notice));
    if (op.kind === "graph" && !op.settings.ranking) details.append(element("p", "Low effort skips model ranking."));
    for (const batch of op.batches || []) {
      const child = operation(batch, "Batch " + batch.number);
      if (batch.outcome !== "complete") {
        child.append(element("p", batch.attempts.length ? "No completed scoring response." : "Scoring did not start."));
      }
      for (const candidate of batch.candidates) {
        const item = element("div", "", "run-candidate");
        const decision = decisions[candidate.decision] || "No recorded selection";
        item.append(element("strong", decision + (candidate.score ? " · Score " + candidate.score + "/5" : "")));
        item.append(element("p", candidate.relationship.join(" → ").replaceAll("_", " ")));
        const refs = element("details");
        refs.append(element("summary", "Identifiers"), element("p", candidate.edge_id));
        for (const ref of candidate.evidence) {
          const selected = candidate.selected?.includes(ref.number) ? "Selected span · " : "";
          item.append(element("p", selected + [names([ref.collection]), ref.locator].filter(Boolean).join(" · ")));
          refs.append(element("p", "Span " + ref.number + " · " + (ref.id || ref.passage_id)));
        }
        item.append(refs);
        child.append(item);
      }
      details.append(child);
    }
    if (op.skipped?.length) {
      const skipped = element("details", "", "run-step");
      skipped.append(element("summary", `Skipped before scoring · ${op.skipped.length}`));
      for (const item of op.skipped) skipped.append(element("p", decisions[item.decision] + " · " + item.edge_id));
      details.append(skipped);
    }
    return details;
  }

  fields(body, [["Revision ID", record.revision_id], ["Started", date(record.started_at)],
    ["Ended", date(record.ended_at)], ["Effort", session.settings.effort],
    ["Search sources", names(session.settings.collections)], ["Graph sources", names(session.settings.graph_collections) || "Off"]]);
  body.append(element("h3", "Operations"));
  for (const step of steps) {
    const name = step.kind === "graph" ? "Graph hop " + step.hop : step.kind === "search" ? "Passage search" : "Commentary";
    body.append(operation(step, name));
  }
}
