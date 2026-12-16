"use strict";

// Bind only the rendered research text. Never infer a quotation by searching the page.
const highlightSources = new WeakMap();
let askOrigin = null;

function selectable(node, owner, spec, text = node.textContent, offset = 0) {
  if (!demonstration && owner && !owner.pruned_by && text) {
    highlightSources.set(node, {owner, spec, text, offset});
  }
  return node;
}

function selectablePassage(node, owner, passage, edgeId) {
  if (passage && !passage.source_deleted && !passage.access_revoked && passage.source?.chunk_id) {
    selectable(node, owner, {kind: "passage", passage_id: passage.id, edge_id: edgeId});
  }
  return node;
}

function selectedResearch(range) {
  function point(node, index) {
    for (let el = node; el; el = el.parentNode) {
      if (el.matches?.("button,a,summary,input,textarea")) return;
      const data = highlightSources.get(el);
      if (!data) continue;
      const prefix = document.createRange();
      prefix.selectNodeContents(el);
      prefix.setEnd(node, index);
      return {...data, at: data.offset + prefix.toString().length};
    }
  }
  const a = point(range.startContainer, range.startOffset);
  const b = point(range.endContainer, range.endOffset);
  if (!a || a.spec !== b?.spec) return;
  const raw = a.text.slice(a.at, b.at);
  const text = raw.trim();
  if (!text) return;
  // DOM offsets count UTF-16 units. Stored passage offsets count Unicode code points.
  const start = Array.from(a.text.slice(0, a.at + raw.length - raw.trimStart().length)).length;
  return {owner: a.owner, highlight: {...a.spec, text, start}};
}

function highlightMessage(text) {
  const message = byId("selection-message");
  message.textContent = text;
  message.hidden = !text;
  clearTimeout(highlightMessage.timer);
  if (text) highlightMessage.timer = setTimeout(() => message.hidden = true, 6500);
}

function displayAskOrigin(origin) {
  const box = byId("saved-origin");
  box.hidden = !origin;
  box.replaceChildren();
  if (!origin) return;
  const link = element("a", "From highlighted " + origin.kind + " · " + origin.title);
  link.href = branchLink(origin.session_id, origin.branch_id);
  box.append(link, element("blockquote", origin.highlight.text));
}

function setAskOrigin(origin) {
  askOrigin = origin;
  const box = byId("ask-origin");
  box.hidden = !origin;
  box.replaceChildren();
  if (!origin) return;
  const clear = element("button", "Remove link", "button quiet compact");
  clear.type = "button";
  clear.onclick = () => setAskOrigin(null);
  box.append(element("span", "From highlighted " + origin.highlight.kind + " · Edit the question before submitting."), clear);
}

async function askFromHighlight(session, origin) {
  const field = byId("question");
  const settings = session.settings;
  if (field.value.trim() && field.value !== editorResult?.question && field.value !== session.question &&
      !window.confirm("Replace your unsent Ask question with the highlighted text?")) return;
  if (needsSources) await loadLiveSources();
  if (needsSources) throw new Error("Reopen Ask and refresh the available sources.");
  const selected = new Set([...settings.collections, ...Object.keys(settings.documents || {})]);
  for (const input of document.querySelectorAll("#source-filters input")) {
    input.checked = selected.delete(input.value);
    input.onchange?.();
  }
  if (selected.size) highlightMessage("Some original sources are unavailable. Review the checked sources before asking.");
  byId("expand-graph").checked = !!settings.expand;
  byId("follow-other-sources").checked = !!settings.follow_other_sources;
  updateGraphOptions();
  byId("ask-effort").value = session.retrieval?.preset || settings.effort || "low";
  const model = byId("ask-model");
  if (Array.from(model.options).some(opt => opt.value === session.model)) model.value = session.model;
  field.value = origin.highlight.text;
  setAskOrigin(origin);
  field.dispatchEvent(new Event("input"));
  location.hash = "ask";
  requestAnimationFrame(() => {
    field.focus();
    field.scrollIntoView({block:"center"});
  });
}

function highlightNote(origin) {
  const dialog = byId("highlight-note");
  const form = dialog.querySelector("form");
  const draft = form.querySelector("textarea");
  const save = form.querySelector("[type=submit]");
  const {session_id, ...target} = origin;
  dialog.querySelector("blockquote").textContent = origin.highlight.text;
  draft.value = "";
  save.disabled = false;
  form.querySelector("[role=alert]").textContent = "";
  form.onsubmit = async event => {
    event.preventDefault();
    if (!draft.value.trim()) return draft.focus();
    save.disabled = true;
    try {
      await request("/api/research/" + session_id + "/notebook/note", {target: {...target, kind:"branch"}, text:draft.value});
      dialog.close();
      highlightMessage("Private note saved with the highlighted text.");
      refreshHighlightNotebook(session_id);
    } catch (error) {
      form.querySelector("[role=alert]").textContent = error.message;
      save.disabled = false;
    }
  };
  dialog.showModal();
  draft.focus();
}

function refreshHighlightNotebook(id) {
  const view = notebookView;
  if (view?.session.session_id === id && view.current()) view.refresh().catch(view.error);
}

async function useHighlight(action, selection) {
  let {owner, highlight} = selection;
  const path = id => "/api/research/" + id;
  if (owner.contributor) {
    const {branch_id, revision_id} = owner.contributor;
    owner = await request(path(owner.session_id) + (branch_id ? "/branches/" + branch_id : "/evidence"));
    if (owner.revision_id !== revision_id) throw new Error("Reopen the combined graph to refresh this passage.");
  }
  if (owner.shared) {
    if (!window.confirm("Create a private fork of this shared version to continue? The original will stay unchanged.")) return;
    const fork = await request("/api/peer/fork?include_items=true", {version_id: owner.shared});
    const key = fork.items[owner.key];
    const bid = key.startsWith("branch:") ? key.slice(7) : null;
    owner = await request(path(fork.session_id) + (bid ? "/branches/" + bid : "/evidence"));
    if (!bid) highlight = {...highlight, synthesis_id:key.slice(10)};
    location.hash = branchLink(fork.session_id, bid);
  }
  let session = typeof owner === "string" ? await request(path(owner) + "/evidence") : owner;
  const {session_id, branch_id, revision_id} = session;
  const origin = {session_id, branch_id, revision_id, highlight};
  const saved = highlight.synthesis_id && ["ask", "delve"].includes(action)
    ? await request(path(session_id) + "/synthesis?version_id=" + highlight.synthesis_id) : null;
  if (session.settings.fork_container && saved?.inputs.source_settings) {
    session = {...session, settings:saved.inputs.source_settings, model:saved.model, question:saved.question};
  }
  if (action === "ask") return askFromHighlight(session, origin);
  if (action === "note") return highlightNote(origin);
  if (action === "pin") {
    await request(path(session_id) + "/notebook/pin", {branch_id, revision_id, highlight});
    highlightMessage("Selection pinned to this research session.");
    refreshHighlightNotebook(session_id);
    return;
  }
  const claim = ["commentary", "finding"].includes(highlight.kind);
  const preview = {highlight, saved, title: claim ? "Investigate highlighted claim" : "Highlighted passage"};
  return openDelve(session_id, session, preview, undefined, highlight.window);
}

function bindHighlights() {
  const bar = byId("selection-actions");
  const note = byId("highlight-note");
  note.querySelector("[type=button]").onclick = () => note.close();
  const field = byId("question");
  field.addEventListener("input", () => {
    if (!field.value.trim()) setAskOrigin(null);
    field.setCustomValidity(field.value.length > field.maxLength
      ? "Shorten the question to 1,200 characters before submitting." : "");
  });
  let active;
  function hide() {
    active = null;
    bar.hidden = true;
  }
  function update() {
    if (bar.contains(document.activeElement) && active) return;
    const selection = window.getSelection();
    if (mode !== "live" || document.querySelector("dialog[open]") || !selection?.rangeCount || selection.isCollapsed) return hide();
    const range = selection.getRangeAt(0);
    active = selectedResearch(range);
    if (!active) return hide();
    const rect = range.getBoundingClientRect();
    if (rect.bottom < 0 || rect.top > innerHeight) return hide();
    bar.querySelector('[data-action="pin"]').hidden = ["commentary","finding"].includes(active.highlight.kind);
    bar.hidden = false;
    const left = (rect.left + rect.right - bar.offsetWidth) / 2;
    const above = rect.top - bar.offsetHeight - 8;
    bar.style.left = Math.max(6, Math.min(left, innerWidth - bar.offsetWidth - 6)) + "px";
    bar.style.top = Math.max(6, above >= 6 ? above : Math.min(innerHeight - bar.offsetHeight - 6, rect.bottom + 8)) + "px";
  }
  document.addEventListener("selectionchange", update);
  window.addEventListener("resize", () => { if (active) update(); });
  window.addEventListener("hashchange", hide);
  document.addEventListener("scroll", () => { if (active) update(); }, true);
  document.addEventListener("pointerdown", event => {
    if (!bar.contains(event.target)) hide();
  });
  document.addEventListener("keydown", event => {
    if (!active) return;
    if (event.key === "Escape") hide();
    else if (event.key === "Tab" && !event.shiftKey && !bar.contains(document.activeElement)) {
      event.preventDefault();
      bar.querySelector("button").focus({preventScroll:true});
    }
  });
  bar.onmousedown = event => event.preventDefault();
  bar.onfocusout = event => { if (!bar.contains(event.relatedTarget)) hide(); };
  bar.onclick = event => {
    const action = event.target.closest("button")?.dataset.action;
    if (!action || !active) return;
    const selection = active;
    hide();
    window.getSelection().removeAllRanges();
    if (Array.from(selection.highlight.text).length > 12000) return highlightMessage("Select up to 12,000 characters.");
    useHighlight(action, selection).catch(error => highlightMessage(error.message));
  };
}
