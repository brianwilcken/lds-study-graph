"use strict";

const form = document.getElementById("registration-form");
const error = document.getElementById("request-error");
const reason = form.elements.justification;
const button = form.querySelector("button");

function updateCount() {
  document.getElementById("reason-count").textContent = Array.from(reason.value).length + " / 250";
}
reason.addEventListener("input", updateCount);
updateCount();

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  error.hidden = true;
  button.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Study-Request": "1" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    if (response.status !== 202) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(detail.detail || "Could not submit your request. Try again.");
    }
    form.reset();
    document.getElementById("application").hidden = true;
    document.getElementById("request-heading").textContent = "Request received";
    const receipt = document.getElementById("receipt");
    receipt.hidden = false;
    receipt.focus();
  } catch (err) {
    error.textContent = err.message;
    error.hidden = false;
    button.disabled = false;
  }
});
button.disabled = false;
