"use strict";

function setupTutorials() {
  const help = byId("tutorial-help"), menu = byId("tutorial-menu"), list = byId("tutorial-list");
  const tour = byId("tour"), stage = byId("tour-stage"), bubble = byId("tour-bubble");
  const instructions = byId("tour-instructions"), highlight = byId("tour-highlight");
  const back = byId("tour-back"), next = byId("tour-next"), pause = byId("tour-pause"), exit = byId("tour-exit");
  const status = byId("tour-status");
  let lessons, progress, lesson, index, frame, data, previous, stepController;
  let saving = Promise.resolve(), busy = false, failed = false, target, action;
  const post = body => fetch("/api/tutorials", {
    method: "POST", keepalive: true, headers: {"Content-Type":"application/json", "X-Study-Request":"1"},
    body: JSON.stringify(body),
  }).then(checkResponse).then(response => response.json());
  const current = () => lesson.steps[index];

  function save(update) {
    // Keep rapid forward/back clicks in order. Store only catalog IDs, never form contents.
    saving = saving.then(() => post(update)).catch(() => {
      const message = "Progress could not be saved. Check your connection and try again.";
      if (tour.open) status.textContent = message;
      else showError("workspace-error", message);
    });
  }

  function remember(state) {
    const entry = {version: lesson.version, step: current().id, status: state};
    progress[lesson.id] = entry;
    save({lesson: lesson.id, version: entry.version, step: entry.step, action: state});
  }

  function button(text, run, primary = false) {
    const b = element("button", text, "button compact " + (primary ? "primary" : "quiet"));
    b.type = "button";
    b.onclick = run;
    return b;
  }

  function capturePlace() {
    previous = {focus: document.activeElement, x: scrollX, y: scrollY};
  }
  function restorePlace() {
    if (!previous) return;
    if (previous.focus === document.body) document.activeElement?.blur();
    else (previous.focus?.isConnected ? previous.focus : help).focus({preventScroll: true});
    window.scrollTo(previous.x, previous.y);
    previous = null;
  }
  function dismiss() {
    if (menu.dataset.welcome) save({action: "dismiss"});
    menu.close();
    restorePlace();
  }
  byId("tutorial-close").onclick = dismiss;
  menu.oncancel = event => { event.preventDefault(); dismiss(); };

  function showHelp(welcome) {
    if (welcome) capturePlace();
    list.replaceChildren();
    menu.dataset.welcome = welcome ? "yes" : "";
    byId("tutorial-title").textContent = welcome ? "Welcome to PONDER Restoration Studies" : "Help & Tutorials";
    if (welcome) {
      const actions = element("div", "", "tutorial-actions");
      actions.append(button("Take the guided tour", () => begin(lessons[0], 0), true),
        button("Explore on my own", dismiss));
      list.append(element("p", "How does Alma distinguish faith from knowledge? Follow a citation, read the surrounding verses and try a follow-up question. This five-minute example uses saved results and leaves your research untouched."), actions);
    } else {
      list.append(element("p", "Practice with a recorded investigation. Only your lesson progress is saved."));
      const shortcuts = element("div", "", "tutorial-actions");
      list.append(shortcuts);
      for (const item of lessons) {
        if (item.section) {
          const heading = element("h3", item.section, "lesson-section");
          heading.tabIndex = -1;
          list.append(heading);
          shortcuts.append(button("Jump to " + item.section.toLowerCase() + " ↓", () => {
            heading.focus({preventScroll: true});
            heading.scrollIntoView({block: "start"});
          }));
        }
        const saved = progress[item.id];
        const row = element("article", "", "tutorial-lesson");
        row.dataset.lesson = item.id;
        const title = element("h3", item.title);
        title.append(element("span", item.minutes + " min"));
        row.append(title, element("p", item.goal));
        const actions = element("div", "", "tutorial-actions");
        const pos = item.steps.findIndex(step => step.id === saved?.step);
        const outdated = saved && (saved.version !== item.version || pos < 0);
        if (outdated) {
          row.append(element("p", "This lesson changed. Restart to follow the updated steps.", "manual-status"));
        } else if (saved?.status === "paused") {
          actions.append(button("Resume", () => begin(item, pos), true),
            element("span", "Step " + (pos + 1) + " of " + item.steps.length));
        } else if (saved?.status === "completed") {
          actions.append(element("strong", "Completed"));
        }
        const label = !saved ? "Start" : saved.status === "completed" && !outdated ? "Replay" : "Restart";
        actions.append(button(label, () => begin(item, 0), !actions.querySelector("button")));
        for (const b of actions.querySelectorAll("button")) b.setAttribute("aria-label", b.textContent + " " + item.title);
        row.append(actions);
        list.append(row);
      }
    }
    menu.showModal();
    menu.scrollTop = 0;
    list.querySelector("button").focus({preventScroll:true});
  }

  async function openMenu(initial) {
    if (!initial && !previous) capturePlace();
    help.disabled = true;
    try {
      await saving;
      const response = await post({action:"open"});
      ({lessons, progress} = response);
      if (!initial || response.invite) showHelp(initial);
    } catch (error) {
      previous = null;
      if (!initial) showError("workspace-error", "Could not load tutorials. " + error.message);
    } finally {
      help.disabled = false;
    }
  }
  help.hidden = false;
  help.onpointerdown = capturePlace;
  help.onclick = () => openMenu(false);
  openMenu(true);

  function begin(item, position) {
    menu.close();
    lesson = item;
    navigate(position);
  }

  function leave(state) {
    if (!tour.open) return;
    remember(state);
    stepController.abort();
    stage.replaceChildren();
    frame = data = target = action = null;
    tour.close();
    restorePlace();
    if (location.hash === "#library" && libraryTimer) libraryTimer = setTimeout(refreshLibrary, 1500);
  }
  exit.onclick = () => leave("exited");
  tour.oncancel = event => { event.preventDefault(); leave("exited"); };
  back.onclick = () => { if (!busy && index) navigate(index - 1); };
  next.onclick = () => {
    if (busy) return;
    if (failed) navigate(index);
    else advance();
  };
  function advance() {
    if (busy || !tour.open) return;
    if (index + 1 < lesson.steps.length) navigate(index + 1);
    else leave(failed ? "exited" : "completed");
  }

  // The isolated frame gets fresh static markup, never a copy of the reader's DOM.
  // A restrictive policy blocks network APIs and form submissions even on script failure.
  async function loadFrame(signal) {
    const [markup, recording] = await Promise.all([
      fetch("/assets/index.html", {signal, cache:"no-store"}).then(checkResponse).then(r => r.text()),
      fetch("/assets/alma.json?v=1", {signal}).then(checkResponse).then(r => r.json()),
    ]);
    signal.throwIfAborted();
    data = recording;
    frame = document.createElement("iframe");
    frame.title = "PONDER demonstration workspace";
    frame.tabIndex = -1;
    const ready = new Promise(resolve => frame.addEventListener("load", resolve, {once:true, signal}));
    const template = new DOMParser().parseFromString(markup, "text/html");
    template.documentElement.setAttribute("data-demonstration", "");
    const policy = template.createElement("meta");
    policy.httpEquiv = "Content-Security-Policy";
    policy.content = "connect-src 'none'; form-action 'none'; object-src 'none'; frame-src 'none'";
    template.head.prepend(policy);
    for (const name of ["demo", "demo-notebook", "demo-peer", "demo-authority", "demo-publication"]) {
      const script = template.createElement("script");
      script.defer = true;
      script.src = "/assets/" + name + ".js?v=pub1";
      template.head.append(script);
    }
    frame.srcdoc = "<!doctype html>" + template.documentElement.outerHTML;
    stage.replaceChildren(frame);
    await ready;
    signal.throwIfAborted();
  }

  function keyboard(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      leave("exited");
    } else if (event.key === "Tab") {
      event.preventDefault();
      const items = [action || target, back, next, pause, exit].filter(el => el && !el.disabled && !el.hidden);
      const at = items.indexOf(event.target);
      const offset = at < 0 ? (event.shiftKey ? items.length - 1 : 0) : (at + (event.shiftKey ? -1 : 1) + items.length) % items.length;
      items[offset].focus({preventScroll:true});
    }
  }
  tour.addEventListener("keydown", keyboard);

  function connectPractice(signal) {
    const doc = frame.contentDocument;
    const select = action?.tagName === "SELECT";
    const click = event => {
      if (select && action.contains(event.target)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (action?.contains(event.target) || (action?.type === "checkbox" && action.closest("label")?.contains(event.target))) advance();
    };
    const options = {capture:true, signal};
    doc.addEventListener("click", click, options);
    for (const name of ["submit", "dragover", "drop", "auxclick"]) {
      doc.addEventListener(name, event => { event.preventDefault(); event.stopImmediatePropagation(); }, options);
    }
    doc.addEventListener("keydown", event => {
      if (!select && action && event.target === action && ["Enter"," "].includes(event.key)) {
        event.preventDefault();
        if (!event.repeat) advance();
      } else keyboard(event);
    }, options);
    if (select) {
      action.addEventListener("change", () => {
        if (action.value === data.faith) advance();
        else status.textContent = "Choose faith from the list or choose Show me.";
      }, {signal});
      frame.contentWindow.practiceGraph(data.faith, advance, signal);
    }
  }

  function position() {
    if (!target?.isConnected || !tour.open || failed) return;
    const viewport = frame.contentWindow;
    const box = bubble.getBoundingClientRect();
    const width = tour.clientWidth, height = tour.clientHeight;
    const wide = width >= 1000 && height >= 540;
    stage.style.bottom = wide ? "0px" : (box.height + 12) + "px";
    const focus = action || target;
    target.scrollIntoView({block:"center", inline:"nearest", behavior:"instant"});
    if (action) focus.scrollIntoView({block:"nearest", inline:"nearest", behavior:"instant"});
    viewport.focusDemoGraph();
    const rect = target.getBoundingClientRect();
    let x = Math.max(4, rect.left - 6), y = Math.max(4, rect.top - 6);
    let right = Math.min(width - 4, rect.right + 6), bottom = Math.min(stage.clientHeight - 4, rect.bottom + 6);
    if (wide && right + box.width + 38 > width && x < box.width + 38) {
      // A wide target needs its own row above the instruction bubble.
      stage.style.bottom = (box.height + 22) + "px";
      target.scrollIntoView({block:"center", behavior:"instant"});
      if (action) focus.scrollIntoView({block:"nearest", behavior:"instant"});
      const resized = target.getBoundingClientRect();
      y = Math.max(4, resized.top - 6);
      bottom = Math.min(stage.clientHeight - 4, resized.bottom + 6);
    }
    Object.assign(highlight.style, {left:x+"px", top:y+"px", width:(right-x)+"px", height:(bottom-y)+"px"});
    if (wide && stage.clientHeight === height) {
      bubble.style.left = (x > box.width + 38 ? x - box.width - 22 : right + 22) + "px";
      bubble.style.top = Math.max(12, Math.min(height-box.height-12, (y+bottom-box.height)/2)) + "px";
    } else {
      bubble.style.left = ((width-box.width)/2) + "px";
      bubble.style.top = (height-box.height-6) + "px";
    }
  }

  function recover() {
    stepController.abort();
    frame?.remove();
    frame = action = target = null;
    busy = false;
    failed = true;
    highlight.hidden = true;
    tour.classList.remove("ready");
    byId("tour-title").textContent = "This step couldn’t open";
    byId("tour-copy").textContent = "Retry the demonstration, skip this step or return to your workspace.";
    back.disabled = index === 0;
    next.disabled = false;
    next.textContent = "Retry";
    pause.textContent = "Skip step";
    pause.onclick = advance;
    instructions.focus();
  }

  async function navigate(positionIndex) {
    stepController?.abort();
    stepController = new AbortController();
    const {signal} = stepController;
    const timeout = setTimeout(recover, 9000);
    signal.addEventListener("abort", () => clearTimeout(timeout), {once:true});
    index = positionIndex;
    const step = current();
    busy = true;
    failed = false;
    action = target = null;
    remember("paused");
    highlight.hidden = true;
    tour.classList.remove("ready");
    back.disabled = next.disabled = true;
    pause.textContent = "Pause";
    pause.onclick = () => leave("paused");
    status.textContent = "";
    byId("tour-title").textContent = "Opening the example…";
    byId("tour-copy").textContent = "";
    byId("tour-count").textContent = "Step " + (index+1) + " of " + lesson.steps.length;
    byId("tour-progress").max = lesson.steps.length;
    byId("tour-progress").value = index+1;
    if (!tour.open) tour.showModal();
    try {
      if (!frame) await loadFrame(signal);
      signal.throwIfAborted();
      const view = frame.contentWindow;
      await view.renderDemonstration(step, data);
      signal.throwIfAborted();
      // Native details toggles, layout and graph canvases may take several frames.
      do {
        await new Promise(resolve => requestAnimationFrame(resolve));
        signal.throwIfAborted();
        ({target, action} = view.demoElements(step));
      } while (!target?.getClientRects().length || (step.action && !action?.getClientRects().length));
      clearTimeout(timeout);
      target.classList.add("demo-target");
      if (!action) target.tabIndex = 0;
      connectPractice(signal);
      next.textContent = index === lesson.steps.length-1 ? "Finish" : action ? "Show me" : "Next";
      next.disabled = false;
      back.disabled = index === 0;
      byId("tour-title").textContent = step.title;
      byId("tour-copy").textContent = step.text;
      tour.classList.add("ready");
      highlight.hidden = false;
      position();
      busy = false;
      instructions.focus({preventScroll:true});
      const observer = new ResizeObserver(position);
      observer.observe(bubble);
      observer.observe(tour);
      signal.addEventListener("abort", () => observer.disconnect(), {once:true});
      window.visualViewport?.addEventListener("resize", position, {signal});
    } catch (error) {
      if (!signal.aborted) {
        console.warn("Tutorial step unavailable", step.id, error);
        recover();
      }
    }
  }
}
