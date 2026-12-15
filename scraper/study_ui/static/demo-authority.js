"use strict";

function exampleAuthority(state) {
  const parent = byId("authority-panel");
  parent.replaceChildren();
  parent.hidden = false;
  const panel = reviewSection(parent, "Historical provenance and authority");
  if (state === "authority-start") return;
  panel.open = true;
  const p = recording.passages[recording.seed];
  const mode = state.includes("past") ? "historical" : state.includes("now") ? "current" : "trace";
  const catalog = {version: "Practice", enabled: true, people: {a: ["Sample speaker"]}, sources: {},
    coverage: "Fictional practice records", reviewer: "Demonstration", verified: "2026-01-01"};
  panel.append(element("p", "Practice only · All historical examples and names here are fictional."));
  const controls = hpForm(panel, catalog);
  const picker = controls.querySelector("select");
  picker.value = mode;
  picker.onchange();
  controls.querySelector("input").value = "1843";
  const result = element("div", "", "hp-result");
  panel.append(result);
  const historical = mode === "historical";
  const record = {number: 1, title: p.title, text: p.quote, authority: "canonical wording", eligible: true,
    represented: [], reasons: [], links: [], kind: "scripture"};
  if (historical) Object.assign(record, {title: "Practice journal", authority: "qualified or personal",
    text: "I remember the lesson on nourishing the seed.", date: "1843", recorded: "1883", person: "a",
    kind: "recollection", reasons: ["Retrospective eyewitness account · 40 calendar years apart."]});
  const check = {point: "Practice teaching", after: "1950", status: "incomplete", matches: [],
    warning: "Teaching over 50 years old. Later guidance may exist outside these results.", collections: ["Practice archive"]};
  hpResult(result, {mode, registry: catalog, as_of: historical ? "1843" : null, question: recording.root.question,
    created: "2026-01-01", revision: "practice", scope: ["Practice archive"], records: [record], findings: [],
    checks: mode === "current" ? [check] : [], traces: [{title: record.title, statements: [1], identity: "unknown", source: {}}]});
  if (state.endsWith("quote") || state.endsWith("witness")) result.querySelector(".hp-entry").open = true;
  if (state.endsWith("trail")) result.querySelector(".hp-trace").open = true;
}
