const form = document.getElementById("chat-form");
const input = document.getElementById("question");
const send = document.getElementById("send");
const messages = document.getElementById("messages");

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

function element(tag, className, text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function addMessage(kind, text) {
  document.getElementById("empty")?.remove();
  const message = element("div", `message ${kind}`);
  message.append(element("div", "text", text));
  messages.append(message);
  messages.scrollTop = messages.scrollHeight;
  return message;
}

function sourceList(sources) {
  const details = element("details", "sources");
  details.append(element("summary", "", `Sources (${sources.length})`));
  const list = element("ul", "");
  for (const s of sources) {
    const page = s.page ? `, page ${s.page}` : "";
    const item = element("li", "");
    item.append(
      element("div", "name", `[${s.n}] ${s.source}${page}`),
      element("p", "snippet", s.snippet),
    );
    list.append(item);
  }
  details.append(list);
  return details;
}

async function ask(question, onEvent) {
  let response;
  try {
    response = await fetch(`${form.dataset.queryUrl}?stream=true`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
  } catch {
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
    if (serverError) throw error;
  }
  if (!complete) throw new Error("The answer was cut off. Please try again.");
}

function resizeInput() {
  input.style.height = "auto";
  // scrollHeight leaves out the border, which border-box sizing includes.
  input.style.height = `${input.scrollHeight + input.offsetHeight - input.clientHeight}px`;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || send.disabled) return;

  addMessage("user", question);
  input.value = "";
  resizeInput();
  send.disabled = true;
  const reply = addMessage("assistant pending", "Thinking...");

  const body = reply.querySelector(".text");
  let answer = "";
  let timer = 0;

  // Follow new text only while the reader is already at the bottom.
  const keepingBottom = (change) => {
    const atBottom = messages.scrollHeight - messages.scrollTop - messages.clientHeight < 40;
    change();
    if (atBottom) messages.scrollTop = messages.scrollHeight;
  };
  const draw = () => {
    timer = 0;
    keepingBottom(() => renderMarkdown(body, answer));
  };

  try {
    await ask(question, ({ token, sources, error }) => {
      if (error) throw new Error(error);
      if (token) {
        answer += token;
        reply.className = "message assistant";
        timer ||= setTimeout(draw, 50); // redraw at most 20 times a second
      }
      if (sources) {
        clearTimeout(timer);
        draw();
        if (sources.length) keepingBottom(() => reply.append(sourceList(sources)));
      }
    });
  } catch (error) {
    clearTimeout(timer);
    if (answer) renderMarkdown(body, answer); // keep what already arrived
    else body.remove();
    reply.className = "message error";
    keepingBottom(() => reply.append(element("div", "notice", error.message)));
  } finally {
    send.disabled = false;
    input.focus();
  }
});

input.addEventListener("input", resizeInput);

input.addEventListener("keydown", (event) => {
  // isComposing: Enter is confirming an IME suggestion, not sending.
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});
