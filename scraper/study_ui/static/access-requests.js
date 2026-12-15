"use strict";

let accessFetch = 0;

function updatePendingCount(count) {
  const badge = byId("access-count");
  badge.hidden = !count;
  badge.textContent = String(count);
  badge.setAttribute("aria-label", count + " pending");
}

function setupAccess(count) {
  byId("access-nav").hidden = false;
  byId("access-refresh").onclick = () => refreshAccess();
  byId("access-filter").onchange = () => refreshAccess();
  updatePendingCount(count);
}

function accessCard(item) {
  const card = element("article", "", "card access-card");
  const date = new Date(item.submitted * 1000).toLocaleString();
  card.append(element("h2", item.full_name), element("p", item.username + " · " + item.email),
    element("small", "Requested " + date), element("p", item.justification, "access-reason"));
  const actions = element("div", "", "access-actions");

  function action(name, label, prompt, message, primary) {
    const button = element("button", label, "button compact " + (primary ? "primary" : "quiet"));
    button.type = "button";
    button.onclick = async () => {
      if (!window.confirm(prompt)) return;
      for (const control of actions.children) control.disabled = true;
      try {
        await request("/api/auth/requests/" + item.id + "/" + name, {});
        await refreshAccess(message);
      } catch (error) {
        showError("access-error", error.message);
        for (const control of actions.children) control.disabled = false;
      }
    };
    actions.append(button);
  }

  if (item.status === "pending") {
    action("approve", "Approve access", "Grant normal research access to " + item.username + "?",
      item.username + " can now sign in.", true);
    action("decline", "Decline", "Decline and delete the request from " + item.username + "? They can apply again.",
      "Request declined and deleted.");
  } else if (item.status === "approved") {
    action("pause", "Pause access", "Sign " + item.username + " out and pause access? Saved research will be kept.",
      "Access paused for " + item.username + ".");
  } else {
    action("resume", "Resume access", "Restore access for " + item.username + "?",
      item.username + " can sign in again.", true);
  }
  card.append(actions);
  return card;
}

async function refreshAccess(message) {
  const current = ++accessFetch;
  const list = byId("access-list");
  list.replaceChildren();
  showError("access-error");
  showError("access-message", "Loading requests…");
  try {
    const { applications } = await request("/api/auth/requests");
    if (current !== accessFetch) return;
    const filter = byId("access-filter");
    const groups = {};
    for (const option of filter.options) {
      const rows = applications.filter(item => item.status === option.value);
      groups[option.value] = rows;
      option.textContent = option.value[0].toUpperCase() + option.value.slice(1) + " (" + rows.length + ")";
    }
    updatePendingCount(groups.pending.length);
    const chosen = groups[filter.value];
    list.append(...chosen.map(accessCard));
    const empty = filter.value === "pending" ? "No requests are waiting for review." : "No " + filter.value + " accounts.";
    showError("access-message", [message, !chosen.length && empty].filter(Boolean).join(" "));
  } catch (error) {
    if (current !== accessFetch) return;
    showError("access-message");
    showError("access-error", error.message);
  }
}
