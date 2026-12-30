const $ = (id) => document.getElementById(id);
const app = $("app");
const form = $("chat-form");
const input = $("question");
const send = $("send");
const stopButton = $("stop");
const scope = $("scope");
const scroller = $("scroller");
const messages = $("messages");
const docList = $("docs");
const view = $("view");
const scrim = $("scrim");
const pageBox = $("page");
const toast = $("toast");

const NO_ANSWER = app.dataset.noAnswer;
const SUPPORTED = { pdf: "PDF", docx: "Word", md: "Markdown", txt: "Text", html: "HTML", htm: "HTML" };
const UNDO_MS = 8000;
const count = new Intl.NumberFormat();
const overlay = matchMedia("(max-width: 1120px)"); // the viewer covers the chat
const phone = matchMedia("(max-width: 760px)"); // the viewer is a bottom sheet
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

function element(tag, className = "", text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function button(className, text = "") {
  const node = element("button", className, text);
  node.type = "button";
  return node;
}

// Cut the middle, because file names differ at the end (version, extension).
function middle(name) {
  const chars = Array.from(name);
  return chars.length > 40 ? `${chars.slice(0, 22).join("")}…${chars.slice(-15).join("")}` : name;
}

async function getJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(`error ${response.status}`);
  return response.json();
}

// ---------- chat history ----------

// Finished turns, kept for this tab only so they survive a refresh.
const STORAGE_KEY = "rag-chat";
let turns = loadTurns();

function loadTurns() {
  try {
    return JSON.parse(sessionStorage.getItem(STORAGE_KEY)) ?? [];
  } catch {
    return [];
  }
}

function saveTurns() {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(turns));
  } catch {
    // Storage is full or blocked: memory still works until the page is refreshed.
  }
}

// The server only reads the last few messages, so don't send more.
function chatHistory() {
  return turns.filter((turn) => turn.answer).slice(-3).flatMap((turn) => [
    { role: "user", content: turn.question },
    { role: "assistant", content: turn.answer },
  ]);
}

// ---------- rendering answers ----------

// Answers and snippets are untrusted text. Use textContent, except for renderMarkdown below.
const escapes = { "&": "&amp;", "<": "&lt;", ">": "&gt;" };
marked.use({
  breaks: true,
  // Show raw HTML in an answer as text instead of interpreting it.
  renderer: { html: ({ text }) => text.replace(/[&<>]/g, (c) => escapes[c]) },
});

// No images or styles: they could make the browser call out to other servers.
const allowed = {
  ALLOWED_TAGS: ["p", "br", "strong", "em", "del", "code", "pre", "blockquote", "ul", "ol", "li",
    "h1", "h2", "h3", "h4", "h5", "h6", "hr", "a", "table", "thead", "tbody", "tr", "th", "td"],
  ALLOWED_ATTR: ["href", "start", "align"],
};
DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "A") {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});

function renderMarkdown(node, markdown) {
  node.innerHTML = DOMPurify.sanitize(marked.parse(markdown), allowed);
}

// Turn "[1]" or "[1, 2]" in the answer into buttons that open the source.
function addCitations(body, sources) {
  const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  const texts = [];
  while (walker.nextNode()) {
    if (!walker.currentNode.parentElement.closest("code, pre, a")) texts.push(walker.currentNode);
  }
  for (const node of texts) {
    const parts = node.data.split(/\[(\d+(?:\s*,\s*\d+)*)\]/);
    if (parts.length === 1) continue;
    const out = [];
    let claim = null;
    parts.forEach((part, i) => {
      if (i % 2 === 0) {
        // The sentence just before a citation is the claim it backs.
        const start = i + 1 < parts.length ? part.search(/[^.!?]+[.!?]*\s*$/) : -1;
        claim = start < 0 ? null : element("span", "claim", part.slice(start).trimEnd());
        out.push(start < 0 ? part : part.slice(0, start));
        if (claim) out.push(claim);
        return;
      }
      for (const n of part.split(",").map(Number)) {
        const source = sources.find((s) => s.n === n);
        if (!source) {
          out.push(`[${n}]`);
          continue;
        }
        const chip = button("chip", String(n));
        chip.setAttribute("aria-label", `Show source ${n}`);
        chip.setAttribute("aria-pressed", "false");
        chip.source = source;
        chip.claim = claim;
        out.push(chip);
      }
    });
    node.replaceWith(...out);
  }
}

function sourceList(sources, refused) {
  const section = element("section", "sources");
  section.append(element("h3", "", refused ? "Closest Passage Found" : "From Your Documents"));
  for (const source of sources) {
    const row = button("btn row source");
    row.setAttribute("aria-pressed", "false");
    row.source = source;
    const page = source.page ? `Page ${source.page}, ` : "";
    const unused = source.cited || refused ? "" : ", not used in the answer";
    const text = element("span", "source-text");
    text.append(
      element("span", "quote", source.quote || source.snippet),
      element("span", "place", `${page}${middle(source.source)}${unused}`),
    );
    row.append(element("span", "num", String(source.n)), text);
    section.append(row);
  }
  return section;
}

// A waiting line with moving dots. Screen readers get the label with a plain ellipsis.
function setStatus(status, label) {
  const dots = element("span", "dots");
  dots.setAttribute("aria-hidden", "true");
  dots.append(element("span", "", "."), element("span", "", "."), element("span", "", "."));
  status.replaceChildren(label, dots);
  $("announce").textContent = `${label}…`;
}

function addTurn(question) {
  const turn = element("article", "turn");
  turn.append(element("h2", question.length > 160 ? "long" : "", question));
  messages.append(turn);
  showStart();
  return turn;
}

function finishTurn(turn, data) {
  turn.querySelector(".status")?.remove();
  const body = turn.querySelector(".answer");
  const refused = data.answer.trim() === NO_ANSWER;
  if (data.searched && data.searched !== data.question) {
    turn.querySelector("h2").after(element("p", "searched", `Searched for: ${data.searched}`));
  }
  if (body) {
    renderMarkdown(body, data.answer);
    addCitations(body, data.sources);
  }
  if (data.stopped) turn.append(element("p", "hint", "You stopped this answer."));
  else if (refused) {
    turn.append(element("p", "hint", "Try different wording, or add a document that covers it."));
  }
  if (data.sources.length) turn.append(sourceList(data.sources, refused));
}

// ---------- asking ----------

let controller = null; // set while an answer is streaming

async function ask(question, source, signal, onEvent) {
  let response;
  try {
    response = await fetch(`${app.dataset.queryUrl}?stream=true`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, source: source || null, history: chatHistory() }),
      signal,
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new Error("Can't reach the server. Check that `rag serve` is running, then try again.");
  }
  if (!response.ok) {
    throw new Error(
      `The server couldn't answer (error ${response.status}). ` +
      "Run `rag doctor` to check Ollama and the models.",
    );
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let complete = false;
  let serverError = false;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      const events = buffer.split("\n\n");
      buffer = events.pop(); // the last piece may still be incomplete
      for (const event of events) {
        const data = JSON.parse(event.slice("data: ".length));
        if (data.sources) complete = true;
        if (data.error) serverError = true;
        onEvent(data);
      }
    }
  } catch (error) {
    if (serverError || signal.aborted) throw error;
  }
  if (!complete) throw new Error("The answer was cut off. Please try again.");
}

function setBusy(busy) {
  send.hidden = busy;
  stopButton.hidden = !busy;
  for (const b of document.querySelectorAll(".sample")) b.disabled = busy;
  showNewChat();
}

function showNewChat() {
  const disabled = Boolean(controller) || !messages.childElementCount;
  for (const b of document.querySelectorAll(".new-chat")) b.disabled = disabled;
}

async function submit(question) {
  if (!question || controller || offline) return;
  if (!docs.some((d) => d.status === "ready")) return;
  commitRemoval(); // a removed document mustn't be searched
  controller = new AbortController();
  const source = scope.value;
  const turn = addTurn(question);
  turn.classList.add("fresh");
  const where = source ? middle(source) : "all documents";
  const status = element("p", "status");
  turn.append(status);
  setStatus(status, `Searching ${where}`);
  input.value = "";
  resizeInput();
  setBusy(true);
  selectTab("chat");
  clearView();
  scroller.scrollTop = scroller.scrollHeight;

  const data = { question, searched: question, answer: "", sources: [] };
  let body = null;
  let timer = 0;
  // Follow new text only while the reader is already at the bottom.
  const keepingBottom = (change) => {
    const atBottom = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80;
    change();
    if (atBottom) scroller.scrollTop = scroller.scrollHeight;
  };
  const draw = () => {
    timer = 0;
    keepingBottom(() => renderMarkdown(body, data.answer));
  };

  try {
    await ask(question, source, controller.signal, (event) => {
      if (event.error) throw new Error(event.error);
      // The question comes back once the search is done; then the model starts work.
      if (event.question) {
        data.searched = event.question;
        setStatus(status, "Thinking");
      }
      if (event.token) {
        data.answer += event.token;
        if (!body) {
          status.remove();
          body = element("div", "answer");
          turn.append(body);
        }
        timer ||= setTimeout(draw, 50); // redraw at most 20 times a second
      }
      if (event.sources) {
        clearTimeout(timer);
        data.sources = event.sources;
        keepingBottom(() => {
          finishTurn(turn, data);
          turn.querySelector(".sources")?.classList.add("fresh");
        });
        turns.push(data);
        saveTurns();
        $("announce").textContent = "Answer ready.";
        // With room beside the chat, show the first source without being asked.
        const first = turn.querySelector(".chip") ?? turn.querySelector(".source");
        if (first && !overlay.matches && !shown) openSource(first, { focus: false });
      }
    });
  } catch (error) {
    clearTimeout(timer);
    if (controller.signal.aborted) {
      data.stopped = true;
      finishTurn(turn, data);
      turns.push(data);
      saveTurns();
    } else {
      status.remove();
      if (body) renderMarkdown(body, data.answer); // keep what already arrived
      keepingBottom(() => turn.append(element("p", "notice", error.message)));
      $("announce").textContent = error.message;
      checkHealth();
    }
  } finally {
    controller = null;
    setBusy(false);
    if (!phone.matches && !view.classList.contains("open")) input.focus();
  }
}

// ---------- documents ----------

let docs = []; // {name, note, status: "ready" | "busy" | "failed"}

function noteFor(name, passages) {
  const extension = name.split(".").pop().toLowerCase();
  const kind = /^https?:\/\//.test(name) ? "Web page" : SUPPORTED[extension] ?? "File";
  return `${kind}, ${count.format(passages)} passage${passages === 1 ? "" : "s"}`;
}

async function loadDocs() {
  let sources;
  try {
    sources = await getJson("/sources");
  } catch {
    return; // the health check explains why the server can't be reached
  }
  const ready = Object.entries(sources)
    .filter(([name]) => name !== removal?.doc.name)
    .map(([name, passages]) => ({ name, note: noteFor(name, passages), status: "ready" }));
  const names = new Set(ready.map((d) => d.name));
  docs = [...ready, ...docs.filter((d) => d.status !== "ready" && !names.has(d.name))];
  renderDocs();
}

function renderDocs() {
  docList.replaceChildren(...docs.map((doc) => {
    const item = element("li", `doc ${doc.status}`);
    item.classList.toggle("current", shown?.source === doc.name);
    item.classList.toggle("fresh", Boolean(doc.fresh));
    doc.fresh = false;
    const open = button("btn row doc-open");
    open.title = doc.name;
    open.disabled = doc.status !== "ready";
    const name = element("span", "clamp", middle(doc.name));
    name.dir = "auto";
    name.translate = false;
    open.append(name, element("span", "doc-note", doc.note));
    open.addEventListener("click", () => showDocument({ source: doc.name, page: 1 }));
    item.append(open);
    if (doc.status !== "busy") {
      const remove = button("btn doc-remove");
      const verb = doc.status === "failed" ? "Dismiss" : "Remove";
      remove.setAttribute("aria-label", `${verb} ${doc.name}`);
      remove.innerHTML = '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" ' +
        'fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round">' +
        '<path d="m4 4 8 8M12 4l-8 8"/></svg>';
      remove.addEventListener("click", () => removeDoc(doc));
      item.append(remove);
    }
    return item;
  }));

  const ready = docs.filter((d) => d.status === "ready");
  $("no-docs").hidden = docs.length > 0;
  $("doc-count").textContent = count.format(ready.length);
  const chosen = scope.value;
  scope.replaceChildren(
    new Option("all documents", ""),
    ...ready.map((d) => new Option(middle(d.name), d.name)),
  );
  scope.value = ready.some((d) => d.name === chosen) ? chosen : "";
  showStart();
}

function showStart() {
  const empty = !messages.childElementCount;
  const ready = docs.some((d) => d.status === "ready");
  $("start").hidden = !(empty && ready);
  $("add-first").hidden = !(empty && !ready);
  showNewChat();
}

// One entry per name, so a second try replaces the first.
function setDoc(name, note, status) {
  docs = [...docs.filter((d) => d.name !== name), { name, note, status, fresh: true }];
  renderDocs();
}

async function ingest(name, url, options) {
  if (removal?.doc.name === name) await commitRemoval();
  setDoc(name, "Reading and indexing…", "busy");
  let report;
  try {
    report = await getJson(url, options);
  } catch {
    setDoc(name, "Not added. Check that Ollama is running, then try again.", "failed");
    checkHealth();
    return;
  }
  if (report.errors.length) {
    const reason = report.errors[0].split(": ").slice(1).join(": ");
    setDoc(name, `Not added. ${reason} Fix that, then try again.`, "failed");
  } else if (!report.sources_added && !report.sources_skipped) {
    setDoc(name, "Not added. No text could be read from it.", "failed");
  } else {
    docs = docs.filter((d) => d.name !== name); // the server may have cleaned up the name
    await loadDocs();
    docList.scrollTop = docList.scrollHeight;
  }
}

// One at a time: the model embeds one document at a time anyway.
let uploads = Promise.resolve();

function addFiles(files) {
  for (const file of files) {
    const extension = file.name.includes(".") ? file.name.split(".").pop().toLowerCase() : "";
    if (!SUPPORTED[extension]) {
      setDoc(file.name, "Not added. Use a PDF, Word, Markdown, text or HTML file.", "failed");
    } else if (!file.size) {
      setDoc(file.name, "Not added. The file is empty.", "failed");
    } else {
      setDoc(file.name, "Waiting…", "busy");
      const body = new FormData();
      body.append("files", file);
      uploads = uploads.then(() => ingest(file.name, "/ingest", { method: "POST", body }));
    }
  }
  if (phone.matches) selectTab("docs");
}

// Removing is delayed until the Undo offer ends.
let removal = null; // {doc, at, timer, left, since}

function removeDoc(doc) {
  if (doc.status === "failed") {
    docs = docs.filter((d) => d !== doc);
    renderDocs();
    return;
  }
  commitRemoval();
  removal = { doc, at: docs.indexOf(doc), left: UNDO_MS };
  docs = docs.filter((d) => d !== doc);
  if (shown?.source === doc.name) clearView();
  renderDocs();
  $("removed").textContent = middle(doc.name);
  toast.classList.add("open");
  resumeToast();
  $("undo").focus({ preventScroll: true });
}

function pauseToast() {
  if (!removal?.timer) return;
  clearTimeout(removal.timer);
  removal.timer = 0;
  removal.left -= Date.now() - removal.since;
}

function resumeToast() {
  if (!removal || removal.timer) return;
  removal.since = Date.now();
  removal.timer = setTimeout(commitRemoval, Math.max(1500, removal.left));
}

async function commitRemoval() {
  if (!removal) return;
  const { doc, timer } = removal;
  clearTimeout(timer);
  removal = null;
  toast.classList.remove("open");
  try {
    // keepalive lets the request finish if the page is closing.
    await getJson(`/sources/${encodeURIComponent(doc.name)}`, { method: "DELETE", keepalive: true });
  } catch {
    setDoc(doc.name, "Not removed. Check that the server is running, then reload.", "failed");
  }
}

function undo() {
  if (!removal) return;
  clearTimeout(removal.timer);
  docs.splice(removal.at, 0, removal.doc);
  removal = null;
  toast.classList.remove("open");
  renderDocs();
}

// ---------- source viewer ----------

let shown = null; // {source, page, quote}
let opener = null;
let viewRequest = 0;

function selectTab(name) {
  app.dataset.view = name;
  $("tab-chat").setAttribute("aria-pressed", String(name === "chat"));
  $("tab-docs").setAttribute("aria-pressed", String(name === "docs"));
  syncUrl();
}

// The open tab, document and page live in the address, so they can be bookmarked.
function syncUrl() {
  const params = new URLSearchParams();
  if (app.dataset.view === "docs") params.set("view", "docs");
  if (shown) {
    params.set("doc", shown.source);
    params.set("page", shown.page);
  }
  const query = params.toString();
  history.replaceState(null, "", query ? `?${query}` : location.pathname);
}

// While the viewer covers the page, keep keyboard and screen readers inside it.
function trapFocus() {
  const covering = overlay.matches && view.classList.contains("open");
  for (const node of app.querySelectorAll(".index, .chat, .topbar, .tabs")) node.inert = covering;
  view.inert = overlay.matches && !covering;
}

function markActive() {
  for (const node of messages.querySelectorAll("[aria-pressed]")) {
    const on = shown !== null && node.source.source === shown.source
      && node.source.quote === shown.quote && node.turnActive === true;
    node.setAttribute("aria-pressed", String(on));
  }
  for (const claim of messages.querySelectorAll(".claim")) claim.classList.remove("on");
  for (const chip of messages.querySelectorAll('.chip[aria-pressed="true"]')) {
    chip.claim?.classList.add("on");
  }
}

function openSource(control, { focus = true } = {}) {
  const { source } = control;
  const turn = control.closest(".turn");
  for (const node of messages.querySelectorAll("[aria-pressed]")) {
    node.turnActive = node.closest(".turn") === turn && node.source.n === source.n;
  }
  showDocument({ source: source.source, page: source.page ?? 1, quote: source.quote }, focus);
}

async function showDocument({ source, page, quote = "" }, focus = true) {
  if (!view.classList.contains("open")) opener = document.activeElement;
  shown = { source, page, quote };
  view.classList.add("open");
  scrim.classList.add("open");
  trapFocus();
  markActive();
  for (const [i, item] of [...docList.children].entries()) {
    item.classList.toggle("current", docs[i].name === source);
  }
  $("view-title").textContent = middle(source);
  $("view-title").title = source;
  $("view-quote").hidden = !quote;
  $("view-quote").firstElementChild.textContent = quote;
  syncUrl();
  if (focus && overlay.matches) $("close").focus({ preventScroll: true });

  const request = ++viewRequest;
  let found;
  try {
    found = await getJson(`/document?${new URLSearchParams({ source, page, quote })}`);
  } catch {
    if (request !== viewRequest) return;
    $("pager").hidden = true;
    pageBox.replaceChildren(element(
      "p", "page-hint", "This document can't be opened. Add it again to see it here.",
    ));
    return;
  }
  if (request !== viewRequest) return; // another source was chosen meanwhile
  $("pager").hidden = found.kind !== "pdf";
  if (found.kind === "pdf") showPage(found);
  else showText(found);
}

function showPage(found) {
  shown.page = found.page;
  shown.pages = found.pages;
  syncUrl();
  $("page-label").textContent = `${count.format(found.page)} of ${count.format(found.pages)}`;
  $("prev").disabled = found.page <= 1;
  $("next").disabled = found.page >= found.pages;
  const sheet = element("div", "sheet scan");
  const image = element("img");
  image.alt = `Page ${found.page} of ${shown.source}`;
  image.width = found.width;
  image.height = found.height;
  image.fetchPriority = "high";
  image.src = `/document/page?${new URLSearchParams({ source: shown.source, page: found.page })}`;
  sheet.append(image);
  found.marks.forEach(([left, top, width, height], i) => {
    const mark = element("span", "hl");
    mark.setAttribute("aria-hidden", "true");
    Object.assign(mark.style, {
      left: `${left}%`, top: `${top}%`, width: `${width}%`, height: `${height}%`,
      animationDelay: `${60 + i * 50}ms`,
    });
    sheet.append(mark);
  });
  pageBox.replaceChildren(sheet);
  // The width and height above reserve the space, so the mark's position is known already.
  const top = found.marks.length ? Math.min(...found.marks.map((m) => m[1])) / 100 : 0;
  requestAnimationFrame(() => {
    pageBox.scrollTop = Math.max(0, top * sheet.offsetHeight - pageBox.clientHeight * 0.3);
  });
}

function showText({ before, hit, after }) {
  const sheet = element("div", "sheet text");
  sheet.append(before);
  const mark = hit ? element("mark", "", hit) : null;
  if (mark) sheet.append(mark);
  sheet.append(after);
  pageBox.replaceChildren(sheet);
  requestAnimationFrame(() => {
    if (mark) mark.scrollIntoView({ block: "center", behavior: "instant" });
    else pageBox.scrollTop = 0;
  });
}

function turnPage(by) {
  if (shown) showDocument({ source: shown.source, page: shown.page + by }, false);
}

function closeView({ restore = false } = {}) {
  if (!view.classList.contains("open") || !overlay.matches) return;
  view.classList.remove("open");
  scrim.classList.remove("open");
  trapFocus();
  shown = null;
  markActive();
  syncUrl();
  if (restore && opener?.isConnected) opener.focus();
}

function clearView() {
  view.classList.remove("open");
  scrim.classList.remove("open");
  viewRequest++;
  shown = null;
  trapFocus();
  markActive();
  $("pager").hidden = true;
  $("view-quote").hidden = true;
  $("view-title").textContent = "Source";
  pageBox.replaceChildren(element("p", "page-hint", "Sources open here, next to the answer."));
  syncUrl();
}

// Phone: pull the sheet down by its header to close it.
let drag = null;
const handle = $("handle");

function place(dy) {
  view.style.transition = scrim.style.transition = "none";
  view.style.transform = `translateY(${dy}px)`;
  scrim.style.opacity = String(1 - Math.max(0, dy) / view.offsetHeight);
}

handle.addEventListener("pointerdown", (event) => {
  if (drag || !phone.matches || event.target.closest("button")) return;
  const at = new DOMMatrixReadOnly(getComputedStyle(view).transform).m42; // catch it mid-flight
  handle.setPointerCapture(event.pointerId);
  drag = { id: event.pointerId, from: event.clientY - at, dy: at, y: event.clientY, t: performance.now(), v: 0 };
  place(at);
});

handle.addEventListener("pointermove", (event) => {
  if (!drag || event.pointerId !== drag.id) return;
  const now = performance.now();
  const raw = event.clientY - drag.from;
  drag.v = (event.clientY - drag.y) / Math.max(now - drag.t, 8);
  drag.y = event.clientY;
  drag.t = now;
  drag.dy = raw < 0 ? -Math.sqrt(-raw) * 1.5 : raw; // resists above its resting place
  place(drag.dy);
});

function endDrag(event) {
  if (!drag || event.pointerId !== drag.id) return;
  const velocity = performance.now() - drag.t < 50 ? drag.v : 0;
  const shut = event.type === "pointerup" && velocity > -0.11
    && (velocity > 0.11 || drag.dy > view.offsetHeight * 0.25);
  drag = null;
  view.style.transition = view.style.transform = "";
  scrim.style.transition = scrim.style.opacity = "";
  if (shut) closeView({ restore: true });
}
handle.addEventListener("pointerup", endDrag);
handle.addEventListener("pointercancel", endDrag);

// ---------- health ----------

let offline = false;
let healthTimer = 0;

async function checkHealth() {
  clearTimeout(healthTimer);
  let problems;
  try {
    ({ problems } = await getJson("/health"));
  } catch {
    problems = ["Can't reach the server. Check that `rag serve` is running."];
  }
  if (offline && !problems.length) loadDocs(); // the list may have failed to load meanwhile
  offline = problems.length > 0;
  $("alert").hidden = !offline;
  $("alert").textContent = offline
    ? `Questions and uploads won't work yet. ${problems.join(" ")} Then run \`rag doctor\` to check.`
    : "";
  const local = app.dataset.local ? ", on this computer" : "";
  $("model-line").textContent = offline
    ? `${app.dataset.model} isn't available`
    : `${app.dataset.model}${local}`;
  send.disabled = offline;
  if (offline) healthTimer = setTimeout(checkHealth, 15000);
}

// ---------- events ----------

function resizeInput() {
  input.style.height = "auto";
  input.style.height = `${input.scrollHeight}px`;
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (question) submit(question);
  else input.focus();
});

input.addEventListener("input", resizeInput);

input.addEventListener("keydown", (event) => {
  // isComposing: Enter is confirming an IME suggestion, not sending.
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

stopButton.addEventListener("click", () => controller?.abort());

for (const b of document.querySelectorAll(".sample")) {
  b.addEventListener("click", () => submit(b.textContent));
}

for (const b of document.querySelectorAll(".new-chat")) {
  b.addEventListener("click", () => {
    turns = [];
    saveTurns();
    messages.replaceChildren();
    clearView();
    selectTab("chat");
    showStart();
    input.focus();
  });
}

messages.addEventListener("click", (event) => {
  const control = event.target.closest(".chip, .source");
  if (control) openSource(control);
});

$("tab-chat").addEventListener("click", () => selectTab("chat"));
$("tab-docs").addEventListener("click", () => selectTab("docs"));
$("close").addEventListener("click", () => closeView({ restore: true }));
scrim.addEventListener("click", () => closeView({ restore: true }));
$("prev").addEventListener("click", () => turnPage(-1));
$("next").addEventListener("click", () => turnPage(1));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeView({ restore: true });
});
overlay.addEventListener("change", () => {
  scrim.classList.toggle("open", view.classList.contains("open"));
  trapFocus();
});

for (const picker of document.querySelectorAll(".file")) {
  picker.addEventListener("change", () => {
    addFiles([...picker.files]);
    picker.value = "";
  });
}

$("url-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const url = $("url").value.trim();
  if (!url) return;
  if (!/^https?:\/\//i.test(url)) {
    setDoc(url, "Not added. Use an address that starts with http:// or https://.", "failed");
    return;
  }
  $("url").value = "";
  setDoc(url, "Waiting…", "busy");
  uploads = uploads.then(() => ingest(url, "/ingest/urls", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ urls: [url] }),
  }));
});

const carriesFiles = (event) => event.dataTransfer.types.includes("Files");
app.addEventListener("dragover", (event) => {
  if (!carriesFiles(event)) return;
  event.preventDefault();
  $("drop").classList.add("open");
});
app.addEventListener("dragleave", (event) => {
  if (!app.contains(event.relatedTarget)) $("drop").classList.remove("open");
});
app.addEventListener("drop", (event) => {
  if (!carriesFiles(event)) return;
  event.preventDefault();
  $("drop").classList.remove("open");
  addFiles([...event.dataTransfer.files]);
});

$("undo").addEventListener("click", undo);
toast.addEventListener("mouseenter", pauseToast);
toast.addEventListener("mouseleave", resumeToast);
toast.addEventListener("focusin", pauseToast);
toast.addEventListener("focusout", resumeToast);
document.addEventListener("visibilitychange", () => (document.hidden ? pauseToast() : resumeToast()));
window.addEventListener("pagehide", commitRemoval);
window.addEventListener("beforeunload", (event) => {
  if (docs.some((d) => d.status === "busy")) event.preventDefault(); // an upload is still running
});
reducedMotion.addEventListener("change", () => pageBox.getAnimations().forEach((a) => a.finish()));

// ---------- start ----------

for (const turn of turns) {
  const node = addTurn(turn.question);
  if (turn.answer) node.append(element("div", "answer"));
  finishTurn(node, { ...turn, sources: turn.sources ?? [] });
}
scroller.scrollTop = scroller.scrollHeight;

const params = new URLSearchParams(location.search);
if (params.get("view") === "docs") selectTab("docs");
trapFocus();
loadDocs().then(() => {
  const source = params.get("doc");
  if (source && docs.some((d) => d.name === source)) {
    showDocument({ source, page: Number(params.get("page")) || 1 }, false);
  }
});
checkHealth();
