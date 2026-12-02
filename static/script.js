// Farmora chat: sends messages to /chat and streams the reply into the page.

const chat = document.getElementById("chat");
const messages = document.getElementById("messages");
const welcome = document.getElementById("welcome");
const form = document.getElementById("chat-form");
const input = document.getElementById("message-input");
const sendBtn = document.getElementById("send-btn");
const newChatBtn = document.getElementById("new-chat");

let busy = false;

// Turn the bot's Markdown (bullets, **bold**, numbered steps) into safe HTML
function renderMarkdown(text) {
  return DOMPurify.sanitize(marked.parse(text));
}

function scrollToBottom() {
  chat.scrollTop = chat.scrollHeight;
}

// Grow the text box as the user types (up to a limit)
function autoGrow() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 160) + "px";
}

function updateSendButton() {
  sendBtn.disabled = busy || input.value.trim() === "";
}

function setBusy(value) {
  busy = value;
  input.disabled = value;
  updateSendButton();
}

// ---------- Message bubbles ----------

function addUserMessage(text) {
  const row = document.createElement("div");
  row.className = "msg-row flex justify-end";

  const bubble = document.createElement("div");
  bubble.className = "msg-user max-w-[85%] sm:max-w-[75%]";
  bubble.textContent = text; // plain text, never HTML

  row.appendChild(bubble);
  messages.appendChild(row);
  scrollToBottom();
}

// Returns { bubble, actions } so the answer can be streamed in
function addBotMessage() {
  const row = document.createElement("div");
  row.className = "msg-row flex items-start gap-3";

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = "🌱";

  const column = document.createElement("div");
  column.className = "flex flex-col gap-1 min-w-0 max-w-[85%] sm:max-w-[80%]";

  const bubble = document.createElement("div");
  bubble.className = "msg-bot";
  bubble.innerHTML =
    '<div class="typing"><span></span><span></span><span></span></div>';

  const actions = document.createElement("div");
  actions.className = "flex gap-1 pl-1";

  column.append(bubble, actions);
  row.append(avatar, column);
  messages.appendChild(row);
  scrollToBottom();

  return { bubble, actions };
}

function addCopyButton(actions, text) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "copy-btn";
  btn.textContent = "📋 Copy";
  btn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = "✅ Copied";
    } catch {
      btn.textContent = "Couldn't copy";
    }
    setTimeout(() => (btn.textContent = "📋 Copy"), 1500);
  });
  actions.appendChild(btn);
}

// ---------- Sending ----------

async function sendMessage(question) {
  if (busy) return;

  welcome.classList.add("hidden");
  addUserMessage(question);
  const { bubble, actions } = addBotMessage();
  setBusy(true);

  let answer = "";
  try {
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: question }),
    });

    if (!response.ok) {
      throw new Error(`Server returned ${response.status}`);
    }

    // Read the answer piece by piece as the server streams it
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      answer += decoder.decode(value, { stream: true });
      bubble.innerHTML = renderMarkdown(answer);
      scrollToBottom();
    }
    answer += decoder.decode();

    if (!answer.trim()) {
      bubble.textContent = "Sorry, I didn't get an answer. Please try again.";
    } else {
      bubble.innerHTML = renderMarkdown(answer);
      addCopyButton(actions, answer);
    }
  } catch (error) {
    console.error(error);
    bubble.textContent =
      "⚠️ Couldn't reach the Farmora server. Make sure app.py is running.";
  } finally {
    setBusy(false);
    input.focus();
    scrollToBottom();
  }
}

// ---------- Events ----------

form.addEventListener("submit", (event) => {
  event.preventDefault(); // stop the page from reloading
  const question = input.value.trim();
  if (!question || busy) return;
  input.value = "";
  autoGrow();
  sendMessage(question);
});

// Enter sends, Shift+Enter adds a new line
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

input.addEventListener("input", () => {
  autoGrow();
  updateSendButton();
});

// Suggestion cards on the welcome screen
document.querySelectorAll(".suggestion").forEach((card) => {
  card.addEventListener("click", () => sendMessage(card.dataset.question));
});

newChatBtn.addEventListener("click", async () => {
  if (busy) return;
  try {
    await fetch("/reset", { method: "POST" });
  } catch (error) {
    console.error(error);
  }
  // Remove all messages but keep the welcome screen
  messages.querySelectorAll(".msg-row").forEach((row) => row.remove());
  welcome.classList.remove("hidden");
  input.value = "";
  autoGrow();
  updateSendButton();
  input.focus();
});

updateSendButton();
input.focus();