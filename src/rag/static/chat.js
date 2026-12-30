const form = document.getElementById("chat-form");
const input = document.getElementById("question");
const send = document.getElementById("send");
const messages = document.getElementById("messages");

// Always use textContent: answers and snippets are untrusted text, not HTML.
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

async function ask(question) {
  let response;
  try {
    response = await fetch(form.dataset.queryUrl, {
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
  return response.json();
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

  try {
    const { answer, sources } = await ask(question);
    reply.className = "message assistant";
    reply.querySelector(".text").textContent = answer;
    if (sources.length) reply.append(sourceList(sources));
  } catch (error) {
    reply.className = "message error";
    reply.querySelector(".text").textContent = error.message;
  } finally {
    send.disabled = false;
    messages.scrollTop = messages.scrollHeight;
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
