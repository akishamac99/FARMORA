// script.js
// Runs the Farmora chat page in the browser.
//
// Sections:
//   1. Page elements and variables
//   2. Helper functions
//   3. Dialog and notices
//   4. Sidebar: list, open, rename and delete chats
//   5. Showing messages
//   6. Sending questions and streaming answers
//   7. Message buttons: copy, edit, regenerate
//   8. Suggested questions
//   9. Button clicks and start-up


// =================================================================
// 1. Page elements and variables
// =================================================================

const sidebar = document.getElementById("sidebar");
const sidebarBackdrop = document.getElementById("sidebar-backdrop");
const chatList = document.getElementById("chat-list");
const newChatBtn = document.getElementById("new-chat-btn");
const clearAllBtn = document.getElementById("clear-all-btn");
const chatTitle = document.getElementById("chat-title");
const deleteChatBtn = document.getElementById("delete-chat-btn");
const chatContainer = document.getElementById("chat-container");
const messagesBox = document.getElementById("messages");
const emptyState = document.getElementById("empty-state");
const starterBox = document.getElementById("starter-suggestions");
const followUpBox = document.getElementById("follow-ups");
const chatForm = document.getElementById("chat-form");
const userInput = document.getElementById("user-input");
const sendBtn = document.getElementById("send-btn");
const sendIcon = document.getElementById("send-icon");
const stopIcon = document.getElementById("stop-icon");
const dialog = document.getElementById("dialog");
const dialogTitle = document.getElementById("dialog-title");
const dialogMessage = document.getElementById("dialog-message");
const dialogInput = document.getElementById("dialog-input");
const dialogConfirm = document.getElementById("dialog-confirm");
const toast = document.getElementById("toast");
const jumpBtn = document.getElementById("jump-btn");

// Must be the same as SOURCES_MARKER in retrieve.py. The server sends it
// after the answer, followed by the list of documents used.
const SOURCES_MARKER = "[[FARMORA_SOURCES]]";

// Must match NO_INFO_START in retrieve.py. Answers containing it are
// shown as a refusal card ("I'm sorry" is from older versions).
const NO_INFO_START = "I couldn't find that in my farming guides";

function isRefusal(text) {
    return text.includes(NO_INFO_START) || text.trim().startsWith("I'm sorry");
}

// Show one source list after the complete answer.
const SHOW_SOURCES = true;

let chats = [];              // all chats shown in the sidebar
let currentChatId = null;    // the open chat (null means a new, unsaved chat)
let currentMessages = [];    // the messages of the open chat
let isAnswering = false;     // true while Farmora is writing an answer
let stopController = null;   // used to stop an answer
let editingIndex = null;     // the question being edited (null if none)

// Lucide icons from the sprite in index.html. The green colour is set by the .icon class.
const icon = (name, extra = "icon-sm") => `<svg class="icon ${extra}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const COPY_ICON = icon("copy");
const CHECK_ICON = icon("check");
const EDIT_ICON = icon("pencil");
const TRASH_ICON = icon("trash-2");
const REGENERATE_ICON = icon("refresh-cw");
const CHAT_ICON = icon("message-square");

const BUTTON_STYLE = "icon-btn";

// Farmora's picture next to its answers
const AVATAR = '<img src="/static/images/logo.png" alt="Farmora" class="logo-tile w-9 h-9 shrink-0 mt-1">';


// =================================================================
// 2. Helper functions
// =================================================================

// Ask the server for data (GET). Throws an error if the request fails.
async function getData(url) {
    const response = await fetch(url);
    return await readResponse(response);
}

// Send data to the server (POST, PATCH or DELETE)
async function sendData(url, method, data) {
    const response = await fetch(url, {
        method: method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data || {})
    });
    return await readResponse(response);
}

async function readResponse(response) {
    let data = {};
    try {
        data = await response.json();
    } catch (error) {
        // The server sent no JSON
    }

    if (!response.ok) {
        const error = new Error(data.error || "The server returned an error.");
        error.status = response.status;
        throw error;
    }
    return data;
}

// Make text safe to put inside HTML (stops "<" from becoming a tag)
function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML.replaceAll('"', "&quot;");
}

// Turn Markdown (like **bold** and - bullets) into safe HTML
function markdownToHtml(text) {
    return DOMPurify.sanitize(marked.parse(text));
}

function scrollToBottom() {
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

// Puts the blinking cursor right after the last word of the answer,
// even inside a list item or heading, instead of on a line below it
const INLINE_TAGS = ["STRONG", "EM", "B", "I", "CODE", "A", "SPAN", "BR", "IMG"];

function addCursor(box) {
    let target = box;
    while (target.lastElementChild && !INLINE_TAGS.includes(target.lastElementChild.tagName)) {
        target = target.lastElementChild;
    }

    const cursor = '<span class="live-cursor" aria-hidden="true"></span>';
    if (target.tagName === "HR") {
        target.insertAdjacentHTML("afterend", cursor);
    } else {
        target.insertAdjacentHTML("beforeend", cursor);
    }
}

// True when the user is at (or near) the bottom of the chat
function isNearBottom() {
    const distance = chatContainer.scrollHeight - chatContainer.scrollTop - chatContainer.clientHeight;
    return distance < 120;
}

// Scrolls down only if the user hasn't scrolled up to read
function followAnswer() {
    if (isNearBottom()) {
        scrollToBottom();
    }
    updateJumpButton();
}

// Shows "Jump to latest" when the user is far from the bottom
function updateJumpButton() {
    const show = currentMessages.length > 0 && !isNearBottom();
    jumpBtn.classList.toggle("hidden", !show);
}

// Remember the open chat so it reopens after a refresh
function rememberChat(chatId) {
    try {
        localStorage.setItem("farmora-last-chat", chatId || "");
    } catch (error) {
        // Some browsers block storage; that's fine
    }
}

function getRememberedChat() {
    try {
        return Number(localStorage.getItem("farmora-last-chat"));
    } catch (error) {
        return null;
    }
}


// =================================================================
// 3. Dialog and notices
// =================================================================

// Shows the dialog and waits for the user's choice.
// Returns true (or the typed text, if there is an input box) when the
// user confirms, and null when they cancel.
let closeDialog = null;

function showDialog({ title, message, confirmText = "OK", danger = false, inputValue = null }) {
    return new Promise((resolve) => {
        const opener = document.activeElement;

        dialogTitle.textContent = title;
        dialogMessage.textContent = message || "";
        dialogMessage.classList.toggle("hidden", !message);
        dialogConfirm.textContent = confirmText;

        // Red button for deleting, green for everything else
        dialogConfirm.classList.toggle("bg-danger", danger);
        dialogConfirm.classList.toggle("hover:opacity-90", danger);
        dialogConfirm.classList.toggle("bg-btn", !danger);
        dialogConfirm.classList.toggle("hover:bg-btnHover", !danger);

        const hasInput = inputValue !== null;
        dialogInput.classList.toggle("hidden", !hasInput);
        dialogInput.value = hasInput ? inputValue : "";

        dialog.classList.remove("hidden");
        dialog.classList.add("flex");
        requestAnimationFrame(() => dialog.classList.add("open"));

        if (hasInput) {
            dialogInput.focus();
            dialogInput.select();
        } else {
            dialogConfirm.focus();
        }

        closeDialog = (confirmed) => {
            closeDialog = null;
            dialog.classList.remove("open", "flex");
            dialog.classList.add("hidden");
            if (opener && opener.focus) opener.focus();

            if (!confirmed) {
                resolve(null);
            } else if (hasInput) {
                const text = dialogInput.value.trim();
                resolve(text === "" ? null : text);
            } else {
                resolve(true);
            }
        };
    });
}

dialogConfirm.addEventListener("click", () => closeDialog && closeDialog(true));

dialog.addEventListener("click", (event) => {
    if (event.target.closest("[data-dialog='cancel']") && closeDialog) closeDialog(false);
});

document.addEventListener("keydown", (event) => {
    if (!closeDialog) return;

    if (event.key === "Escape") {
        event.preventDefault();
        closeDialog(false);
    } else if (event.key === "Enter" && document.activeElement === dialogInput) {
        event.preventDefault();
        closeDialog(true);
    } else if (event.key === "Tab") {
        // Keep the keyboard focus inside the dialog
        const items = [...dialog.querySelectorAll("button, input:not(.hidden)")];
        const first = items[0];
        const last = items[items.length - 1];

        if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    }
});

// A short message at the bottom of the screen
let toastTimer = null;

function showToast(message) {
    toast.textContent = message;
    toast.classList.remove("hidden-toast");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.add("hidden-toast"), 3500);
}


// =================================================================
// 4. Sidebar: list, open, rename and delete chats
// =================================================================

async function loadChats() {
    try {
        chats = await getData("/api/chats");
    } catch (error) {
        showToast("Couldn't load your chats. Is the Farmora server running?");
    }
    showChatList();
    showChatTitle();
}

function showChatList() {
    if (chats.length === 0) {
        chatList.innerHTML = '<p class="px-4 py-3 text-sm text-muted">No chats yet.</p>';
        return;
    }

    let html = "";

    for (const chat of chats) {
        const active = chat.id === currentChatId ? " active" : "";

        // The whole row opens the chat; the rename and delete buttons are separate targets
        html += `
            <div class="chat-item${active}"
                 tabindex="0" role="button" aria-label="Open chat: ${escapeHtml(chat.title)}"
                 ${active ? 'aria-current="true"' : ""}
                 data-action="open" data-id="${chat.id}">
                ${icon("message-square", "icon-sm")}
                <span class="chat-title" title="${escapeHtml(chat.title)}">${escapeHtml(chat.title)}</span>
                <span class="chat-actions">
                    <button class="${BUTTON_STYLE}" data-action="rename" data-id="${chat.id}" title="Rename chat" aria-label="Rename chat">${EDIT_ICON}</button>
                    <button class="${BUTTON_STYLE} danger" data-action="delete" data-id="${chat.id}" title="Delete chat" aria-label="Delete chat">${TRASH_ICON}</button>
                </span>
            </div>`;
    }

    chatList.innerHTML = html;
}

function showChatTitle() {
    const chat = chats.find((item) => item.id === currentChatId);

    if (chat) {
        chatTitle.textContent = chat.title;
        chatTitle.title = chat.title;
        chatTitle.classList.remove("hidden");
        deleteChatBtn.classList.remove("hidden");
    } else {
        chatTitle.classList.add("hidden");
        deleteChatBtn.classList.add("hidden");
    }
}

function startNewChat() {
    if (isAnswering) return;

    currentChatId = null;
    currentMessages = [];
    editingIndex = null;
    rememberChat(null);

    showMessages();
    showChatList();
    showChatTitle();
    loadStarterQuestions();
    userInput.focus();
}

async function openChat(chatId) {
    if (isAnswering) return;

    let chat;
    try {
        chat = await getData(`/api/chats/${chatId}`);
    } catch (error) {
        // The chat was deleted (404), or the server can't be reached
        if (error.status !== 404) showToast("Couldn't open that chat. Please try again.");
        startNewChat();
        await loadChats();
        return;
    }

    currentChatId = chat.id;
    currentMessages = chat.messages;
    editingIndex = null;
    rememberChat(chat.id);

    showMessages();
    showChatList();
    showChatTitle();
    closeSidebar();
}

async function renameChat(chatId) {
    const chat = chats.find((item) => item.id === chatId);
    if (!chat) return;

    const newTitle = await showDialog({
        title: "Rename chat",
        confirmText: "Save",
        inputValue: chat.title
    });

    // null means the user cancelled or left the name empty
    if (newTitle === null || newTitle === chat.title) return;

    try {
        await sendData(`/api/chats/${chatId}`, "PATCH", { title: newTitle });
    } catch (error) {
        showToast("Couldn't rename the chat. Please try again.");
    }
    await loadChats();
}

async function deleteChat(chatId) {
    if (isAnswering) {
        showToast("Please wait for Farmora to finish answering.");
        return;
    }

    const chat = chats.find((item) => item.id === chatId);
    if (!chat) return;

    const confirmed = await showDialog({
        title: "Delete conversation?",
        message: `"${chat.title}" and all of its messages will be permanently deleted. This can't be undone.`,
        confirmText: "Delete",
        danger: true
    });
    if (!confirmed) return;

    try {
        await sendData(`/api/chats/${chatId}`, "DELETE");
    } catch (error) {
        // 404 means it was already deleted, which is what we wanted
        if (error.status !== 404) {
            showToast("Couldn't delete the conversation. Please try again.");
            return;
        }
    }

    if (chatId === currentChatId) {
        startNewChat();
    }
    await loadChats();
    showToast("Conversation deleted.");
}

async function deleteAllChats() {
    if (isAnswering) {
        showToast("Please wait for Farmora to finish answering.");
        return;
    }
    if (chats.length === 0) return;

    const confirmed = await showDialog({
        title: "Delete all chats?",
        message: `All ${chats.length} conversations and their messages will be permanently deleted. This can't be undone.`,
        confirmText: "Delete all",
        danger: true
    });
    if (!confirmed) return;

    try {
        await sendData("/api/chats", "DELETE");
    } catch (error) {
        showToast("Couldn't delete the chats. Please try again.");
        return;
    }

    startNewChat();
    await loadChats();
    showToast("All conversations deleted.");
}

function openSidebar() {
    sidebar.classList.remove("-translate-x-full");
    sidebarBackdrop.classList.remove("hidden");
}

function closeSidebar() {
    sidebar.classList.add("-translate-x-full");
    sidebarBackdrop.classList.add("hidden");
}

// Wide screens: the sidebar stays in place and can be hidden or shown.
// Phones: it slides over the page (openSidebar / closeSidebar above).
const wideScreen = window.matchMedia("(min-width: 768px)");

function setSidebarHidden(hidden) {
    document.body.classList.toggle("sidebar-collapsed", hidden);
    try {
        localStorage.setItem("farmora-sidebar", hidden ? "hidden" : "shown");
    } catch (error) {
        // Storage is blocked; the choice just isn't remembered
    }
}

function showSidebar() {
    if (wideScreen.matches) {
        setSidebarHidden(false);
    } else {
        openSidebar();
    }
}

function hideSidebar() {
    if (wideScreen.matches) {
        setSidebarHidden(true);
    } else {
        closeSidebar();
    }
}

function toggleSidebar() {
    let isHidden;
    if (wideScreen.matches) {
        isHidden = document.body.classList.contains("sidebar-collapsed");
    } else {
        isHidden = sidebar.classList.contains("-translate-x-full");
    }

    if (isHidden) {
        showSidebar();
    } else {
        hideSidebar();
    }
}


// =================================================================
// 5. Showing messages
// =================================================================

function showMessages() {
    followUpBox.innerHTML = "";

    // Show the welcome screen when the chat is empty
    if (currentMessages.length === 0) {
        emptyState.classList.remove("hidden");
    } else {
        emptyState.classList.add("hidden");
    }

    let html = "";

    for (let i = 0; i < currentMessages.length; i++) {
        const isLast = (i === currentMessages.length - 1);
        html += messageHtml(currentMessages[i], i, isLast);
    }

    messagesBox.innerHTML = html;

    // The welcome screen starts at the top, so nothing is hidden
    if (currentMessages.length === 0) {
        chatContainer.scrollTop = 0;
        return;
    }

    if (editingIndex === null) {
        scrollToBottom();
        return;
    }

    // Put the cursor at the end of the question being edited
    const editInput = document.getElementById("edit-input");
    resizeEditBox(editInput);
    editInput.focus();
    editInput.setSelectionRange(editInput.value.length, editInput.value.length);
    editInput.closest(".message").scrollIntoView({ block: "nearest" });
}

function messageHtml(message, index, isLast) {

    // While a question is being edited, the messages after it are faded:
    // saving the edit replaces them
    let faded = "";
    if (editingIndex !== null && index > editingIndex) {
        faded = "opacity-40 pointer-events-none select-none";
    }

    if (message.role === "user") {
        if (index === editingIndex) {
            return editBoxHtml(message, index);
        }

        // A question can be edited once it is saved (has an id)
        let editButton = "";
        if (message.id) {
            editButton = `<button class="${BUTTON_STYLE}" data-action="edit" data-index="${index}" title="Edit question" aria-label="Edit question">${EDIT_ICON}</button>`;
        }

        return `
            <div class="message flex flex-col items-end mt-6 transition-opacity ${faded}">
                <div class="bg-bubble text-white px-5 py-3 rounded-2xl rounded-br-md max-w-[85%] whitespace-pre-wrap break-words shadow-sm leading-relaxed">${escapeHtml(message.content)}</div>
                <div class="message-actions flex gap-1 mt-1">
                    ${editButton}
                    <button class="${BUTTON_STYLE}" data-action="copy" data-index="${index}" title="Copy" aria-label="Copy">${COPY_ICON}</button>
                </div>
            </div>`;
    }

    // Farmora's answer
    let sourcesHtml = "";
    if (SHOW_SOURCES && message.sources && message.sources.length > 0) {
        const sourceItems = message.sources
            .map((source) => `<li class="break-words">${escapeHtml(source)}</li>`)
            .join("");
        sourcesHtml = `
            <div class="mt-4 pt-3 border-t border-line px-1 text-sm w-full">
                <p class="font-semibold text-ink mb-1.5">Sources</p>
                <ol class="list-decimal pl-5 space-y-1 text-muted">${sourceItems}</ol>
            </div>`;
    }

    let stoppedNote = "";
    if (message.stopped) {
        stoppedNote = '<p class="text-xs text-muted italic mt-1 px-2">Answer stopped.</p>';
    }

    let regenerateButton = "";
    if (isLast) {
        regenerateButton = `<button class="${BUTTON_STYLE}" data-action="regenerate" title="Regenerate answer" aria-label="Regenerate answer">${REGENERATE_ICON}</button>`;
    }

    return `
        <div class="message flex gap-3 mt-4 transition-opacity ${isLast ? "is-last" : ""} ${faded}">
            ${AVATAR}
            <div class="flex flex-col items-start min-w-0 flex-1">
                <div class="markdown-content w-full px-5 py-4 rounded-2xl rounded-tl-md bg-surface border border-line shadow-sm break-words leading-relaxed ${isRefusal(message.content) ? "refusal-card" : ""}">${markdownToHtml(message.content)}</div>
                ${sourcesHtml}
                ${stoppedNote}
                <div class="message-actions flex gap-1 mt-1">
                    <button class="${BUTTON_STYLE}" data-action="copy" data-index="${index}" title="Copy" aria-label="Copy">${COPY_ICON}</button>
                    ${regenerateButton}
                </div>
            </div>
        </div>`;
}

// The question turns into a text box with Cancel and Save buttons
function editBoxHtml(message, index) {
    let note = "Farmora will answer the edited question.";
    if (index < currentMessages.length - 1) {
        note = "Farmora will answer the edited question. The messages below will be replaced.";
    }

    return `
        <div class="message edit-box flex flex-col items-end mt-6">
            <div class="w-full max-w-[85%] bg-surface rounded-2xl shadow-sm ring-2 ring-btn p-3">
                <textarea id="edit-input" rows="1" aria-label="Edit your question"
                          class="block w-full max-h-60 resize-none overflow-y-auto outline-none bg-transparent text-ink px-2 py-1">${escapeHtml(message.content)}</textarea>
                <p class="text-xs text-muted px-2 mt-2">${note}</p>
                <div class="flex items-center justify-end gap-2 mt-2">
                    <button data-action="cancel-edit"
                            class="px-4 py-1.5 rounded-xl text-sm text-ink hover:bg-surface2 transition-colors">Cancel</button>
                    <button data-action="save-edit"
                            class="px-4 py-1.5 rounded-xl text-sm text-white bg-btn hover:bg-btnHover transition-colors disabled:opacity-40 disabled:cursor-not-allowed">Save</button>
                </div>
            </div>
        </div>`;
}

function resizeEditBox(box) {
    box.style.height = "auto";
    box.style.height = Math.min(box.scrollHeight, 240) + "px";
}


// =================================================================
// 6. Sending questions and streaming answers
// =================================================================

function setAnswering(answering) {
    isAnswering = answering;

    // While answering, the send button becomes a Stop button
    if (answering) {
        sendIcon.classList.add("hidden");
        stopIcon.classList.remove("hidden");
        sendBtn.title = "Stop";
        newChatBtn.classList.add("opacity-50");
    } else {
        sendIcon.classList.remove("hidden");
        stopIcon.classList.add("hidden");
        sendBtn.title = "Send";
        newChatBtn.classList.remove("opacity-50");
    }
}

async function sendQuestion(question) {
    question = question.trim();
    if (question === "" || isAnswering) return;

    // A new chat is saved when its first question is sent
    if (currentChatId === null) {
        try {
            const chat = await sendData("/api/chats", "POST");
            currentChatId = chat.id;
            rememberChat(chat.id);
        } catch (error) {
            showToast("Couldn't start a new chat. Is the Farmora server running?");
            userInput.value = question;
            return;
        }
    }

    editingIndex = null;

    // Show the question right away
    currentMessages.push({ role: "user", content: question });
    showMessages();

    await streamAnswer(`/api/chats/${currentChatId}/messages`, { message: question });
}

async function regenerateAnswer() {
    if (isAnswering) return;

    // Remove the old answer from the screen
    const lastMessage = currentMessages[currentMessages.length - 1];
    if (lastMessage && lastMessage.role === "assistant") {
        currentMessages.pop();
    }
    editingIndex = null;
    showMessages();

    await streamAnswer(`/api/chats/${currentChatId}/regenerate`, {});
}

// Shows the answer a few words at a time, however fast it arrives.
// Farmora's answers are lines copied from the knowledge base, so they can
// arrive almost all at once; this keeps the reply readable as it appears.
const REVEAL_MIN_CHARACTERS = 3;   // smallest step per frame (about 180 characters a second)
const REVEAL_CATCH_UP_FRAMES = 90; // a backlog is shown within about 1.5 seconds

function createRevealer(answerBox) {
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let text = "";          // everything received so far
    let shown = 0;          // characters on screen
    let frame = null;
    let finishing = false;
    let resolveFinished;
    const finished = new Promise((resolve) => { resolveFinished = resolve; });

    function render() {
        answerBox.innerHTML = markdownToHtml(text.slice(0, shown));
        if (shown < text.length || !finishing) {
            addCursor(answerBox);
        }
        followAnswer();
    }

    function showAll() {
        shown = text.length;
        render();
    }

    function step() {
        frame = null;
        const backlog = text.length - shown;

        if (backlog > 0) {
            let next = shown + Math.max(REVEAL_MIN_CHARACTERS, Math.ceil(backlog / REVEAL_CATCH_UP_FRAMES));
            // End each step on a whole word
            const space = text.slice(next).search(/\s/);
            next = space === -1 ? text.length : next + space;
            shown = Math.min(next, text.length);
            render();
        }

        if (shown < text.length) {
            frame = requestAnimationFrame(step);
        } else if (finishing) {
            resolveFinished();
        }
    }

    return {
        // New text arrived from the server
        update(newText) {
            text = newText;
            if (reduceMotion || document.hidden) {
                showAll();
            } else if (frame === null) {
                frame = requestAnimationFrame(step);
            }
        },
        // The server has finished; resolves once everything is on screen
        finish() {
            finishing = true;
            if (reduceMotion || document.hidden || shown >= text.length) {
                if (frame !== null) cancelAnimationFrame(frame);
                frame = null;
                showAll();
                resolveFinished();
            }
            return finished;
        },
        // Stop pressed or an error: freeze what is on screen
        stop() {
            if (frame !== null) cancelAnimationFrame(frame);
            frame = null;
            resolveFinished();
        }
    };
}

// Changes the waiting message with a short fade
function setWaitStatus(text) {
    const status = document.getElementById("wait-status");
    if (!status) return;
    status.style.opacity = "0";
    setTimeout(() => {
        status.textContent = text;
        status.style.opacity = "1";
    }, 150);
}

// Sends a request, then shows the answer word by word as it arrives
async function streamAnswer(url, data) {
    const chatId = currentChatId;

    // Add an answer bubble with "thinking" dots and a status line
    emptyState.classList.add("hidden");
    messagesBox.insertAdjacentHTML("beforeend", `
        <div class="message flex gap-3 mt-4">
            ${AVATAR}
            <div id="live-answer" class="live-answer is-streaming markdown-content min-w-0 flex-1 px-5 py-4 rounded-2xl rounded-tl-md bg-surface border border-line shadow-sm break-words leading-relaxed">
                <div class="flex items-center gap-3 py-2">
                    <div class="thinking"><span></span><span></span><span></span></div>
                    <span id="wait-status" class="wait-status text-sm text-muted" aria-live="polite">Searching the farming guides…</span>
                </div>
            </div>
        </div>`);
    const answerBox = document.getElementById("live-answer");
    const revealer = createRevealer(answerBox);
    scrollToBottom();

    stopController = new AbortController();
    setAnswering(true);

    let answer = "";
    let finished = false;
    let receivedText = false;

    // Tell the user what's happening while they wait for the answer
    const waitMessages = [
        [2500, "Choosing the right information…"],
        [15000, "Still working on it. Longer answers take a little more time…"]
    ];
    const waitTimers = waitMessages.map(([delay, text]) => setTimeout(() => setWaitStatus(text), delay));

    try {
        const response = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data),
            signal: stopController.signal    // lets the Stop button cancel it
        });

        if (!response.ok) {
            const problem = await readResponse(response).catch((error) => error);
            throw problem;
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        while (true) {
            const { value, done } = await reader.read();
            if (done) break;

            answer += decoder.decode(value, { stream: true });

            // Keep the marker and its JSON payload out of the visible answer.
            // Sources are saved separately by app.py and rendered below the
            // complete answer when the chat is reloaded.
            const markerIndex = answer.indexOf(SOURCES_MARKER);
            const visibleAnswer = markerIndex === -1
                ? answer
                : answer.slice(0, markerIndex);

            if (visibleAnswer.trim() !== "") {
                if (!receivedText) {
                    receivedText = true;
                    waitTimers.forEach(clearTimeout);
                }
                revealer.update(visibleAnswer);
            }
        }

        // Let the last words appear before the chat is reloaded
        await revealer.finish();
        finished = true;

    } catch (error) {
        revealer.stop();
        // error.name is "AbortError" when the user pressed Stop
        if (error.name !== "AbortError") {
            answerBox.textContent = "Sorry, something went wrong. Please try again.";
            console.error(error);
        }
    }

    waitTimers.forEach(clearTimeout);
    answerBox.classList.remove("is-streaming");
    const cursor = answerBox.querySelector(".live-cursor");
    if (cursor) {
        cursor.remove();
    }
    setAnswering(false);

    // Wait a moment so the server can save a stopped answer
    if (!finished) {
        await new Promise((resolve) => setTimeout(resolve, 600));
    }

    // Reload the chat from the database (to get message ids and sources)
    if (chatId === currentChatId) {
        // Remember where the user was reading
        const keepPlace = !isNearBottom();
        const place = chatContainer.scrollTop;

        try {
            const chat = await getData(`/api/chats/${chatId}`);
            currentMessages = chat.messages;
            showMessages();

            if (keepPlace) {
                chatContainer.scrollTop = place;
            }
            updateJumpButton();
        } catch (error) {
            showToast("Couldn't reload the chat. Please refresh the page.");
        }
    }

    await loadChats();

    if (finished) {
        loadFollowUps(chatId);
    }
}

function stopAnswer() {
    if (stopController) {
        stopController.abort();
    }
}


// =================================================================
// 7. Message buttons: copy, edit, regenerate
// =================================================================

async function copyMessage(index, button) {
    const text = currentMessages[index].content;

    try {
        await navigator.clipboard.writeText(text);
    } catch (error) {
        // Older browsers: copy using a hidden text box
        const box = document.createElement("textarea");
        box.value = text;
        document.body.appendChild(box);
        box.select();
        document.execCommand("copy");
        box.remove();
    }

    // Show a check mark for 1.5 seconds
    button.innerHTML = CHECK_ICON;
    setTimeout(() => { button.innerHTML = COPY_ICON; }, 1500);
}

function editQuestion(index) {
    if (isAnswering) return;

    editingIndex = index;
    showMessages();
}

function cancelEdit() {
    editingIndex = null;
    showMessages();
}

async function saveEdit() {
    if (isAnswering || editingIndex === null) return;

    const index = editingIndex;
    const message = currentMessages[index];
    const editInput = document.getElementById("edit-input");
    const newText = editInput.value.trim();

    if (newText === "") return;

    // Nothing changed: keep the conversation as it is
    if (newText === message.content.trim()) {
        cancelEdit();
        return;
    }

    for (const button of messagesBox.querySelectorAll(".edit-box button")) {
        button.disabled = true;
    }

    // Save the new question; the server deletes everything after it,
    // because those answers replied to the old question
    try {
        await sendData(`/api/chats/${currentChatId}/messages/${message.id}`, "PATCH", { content: newText });
    } catch (error) {
        showToast("Couldn't save your edit. Please try again.");
        for (const button of messagesBox.querySelectorAll(".edit-box button")) {
            button.disabled = false;
        }
        return;
    }

    // Show the edited question without the old answers
    currentMessages = currentMessages.slice(0, index + 1);
    currentMessages[index].content = newText;
    editingIndex = null;
    showMessages();

    // Answer the edited question (it is now the last question)
    await streamAnswer(`/api/chats/${currentChatId}/regenerate`, {});
}


// =================================================================
// 8. Suggested questions
// =================================================================

async function loadStarterQuestions() {
    let data;
    try {
        data = await getData("/api/suggestions");
    } catch (error) {
        starterBox.innerHTML = "";
        return;
    }
    let html = "";

    for (const question of data.suggestions) {
        html += `<button class="text-left px-4 py-3 rounded-2xl card text-sm text-ink hover:bg-tint hover:border-brand transition-colors flex items-start gap-3"
                         data-question="${escapeHtml(question)}"><span class="shrink-0 w-7 h-7 rounded-full bg-tint flex items-center justify-center">${icon("leaf")}</span><span class="pt-1">${escapeHtml(question)}</span></button>`;
    }

    starterBox.innerHTML = html;
}

async function loadFollowUps(chatId) {
    followUpBox.innerHTML = '<span class="text-xs text-muted py-1.5">Finding follow-up questions...</span>';

    let data = { suggestions: [] };
    try {
        data = await sendData(`/api/chats/${chatId}/follow-ups`, "POST");
    } catch (error) {
        // Follow-ups are optional; show nothing
    }

    // Skip if the user opened another chat, asked something new or
    // started editing a question
    if (chatId !== currentChatId || isAnswering || editingIndex !== null) return;

    if (data.suggestions.length === 0) {
        followUpBox.innerHTML = "";
        return;
    }

    let html = '<span class="text-xs text-muted py-1.5">Try asking:</span>';

    for (const question of data.suggestions) {
        html += `<button class="px-3 py-1.5 rounded-full bg-surface border border-brand text-sm text-ink hover:bg-tint"
                         data-question="${escapeHtml(question)}">${escapeHtml(question)}</button>`;
    }

    followUpBox.innerHTML = html;
    followAnswer();
}


// =================================================================
// 9. Button clicks and start-up
// =================================================================

// Send button (or Stop button while answering)
chatForm.addEventListener("submit", (event) => {
    event.preventDefault();   // stop the page from reloading

    if (isAnswering) {
        stopAnswer();
        return;
    }

    const question = userInput.value;
    userInput.value = "";
    userInput.style.height = "auto";
    sendQuestion(question);
});

// Enter sends, Shift + Enter adds a new line
userInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        if (!isAnswering) {
            chatForm.requestSubmit();
        }
    }
});

// The text box grows as you type (up to 160px)
userInput.addEventListener("input", () => {
    userInput.style.height = "auto";
    userInput.style.height = Math.min(userInput.scrollHeight, 160) + "px";
});

// Clicks in the sidebar chat list
chatList.addEventListener("click", (event) => {
    const target = event.target.closest("[data-action]");
    if (!target) return;

    const chatId = Number(target.dataset.id);
    const action = target.dataset.action;

    if (action === "open") openChat(chatId);
    if (action === "rename") renameChat(chatId);
    if (action === "delete") deleteChat(chatId);
});

// Clicks on message buttons
messagesBox.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;

    const index = Number(button.dataset.index);
    const action = button.dataset.action;

    if (action === "copy") copyMessage(index, button);
    if (action === "edit") editQuestion(index);
    if (action === "cancel-edit") cancelEdit();
    if (action === "save-edit") saveEdit();
    if (action === "regenerate") regenerateAnswer();
});

// Typing in the edit box: Enter saves, Shift + Enter adds a new line,
// Esc cancels. Save is disabled while the box is empty.
messagesBox.addEventListener("keydown", (event) => {
    if (event.target.id !== "edit-input") return;

    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        saveEdit();
    } else if (event.key === "Escape") {
        event.preventDefault();
        cancelEdit();
    }
});

messagesBox.addEventListener("input", (event) => {
    if (event.target.id !== "edit-input") return;

    resizeEditBox(event.target);
    const saveButton = messagesBox.querySelector("[data-action='save-edit']");
    saveButton.disabled = event.target.value.trim() === "";
});

// Clicks on suggested questions (welcome screen and follow-ups)
function onSuggestionClick(event) {
    const button = event.target.closest("[data-question]");
    if (button) {
        sendQuestion(button.dataset.question);
    }
}
starterBox.addEventListener("click", onSuggestionClick);
document.getElementById("topic-chips").addEventListener("click", onSuggestionClick);

// Enter or Space opens the focused chat in the sidebar
chatList.addEventListener("keydown", (event) => {
    const item = event.target;
    if (!item.classList.contains("chat-item")) return;

    if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openChat(Number(item.dataset.id));
    }
});
followUpBox.addEventListener("click", onSuggestionClick);

// Other buttons
newChatBtn.addEventListener("click", () => {
    startNewChat();
    closeSidebar();
});
clearAllBtn.addEventListener("click", deleteAllChats);
deleteChatBtn.addEventListener("click", () => {
    if (currentChatId !== null) deleteChat(currentChatId);
});
document.getElementById("open-sidebar").addEventListener("click", showSidebar);
document.getElementById("close-sidebar").addEventListener("click", hideSidebar);

// Ctrl + B (Cmd + B on Mac) hides or shows the sidebar
document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "b") {
        event.preventDefault();
        toggleSidebar();
    }
});
chatContainer.addEventListener("scroll", updateJumpButton);

jumpBtn.addEventListener("click", () => {
    chatContainer.scrollTo({ top: chatContainer.scrollHeight, behavior: "smooth" });
});

// Light / Dark mode: the choice is saved and also applied before the page draws
// (see the small script in index.html's <head>)
function setTheme(mode) {
    const dark = mode === "dark";
    document.documentElement.classList.toggle("dark", dark);
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", dark ? "#0e1511" : "#2f7d32");
    try { localStorage.setItem("farmora-theme", mode); } catch (error) { }
}
document.getElementById("theme-toggle").addEventListener("click", () => {
    setTheme(document.documentElement.classList.contains("dark") ? "light" : "dark");
});

// Start-up: load the chats and reopen the last one
async function start() {
    await loadChats();

    const lastChatId = getRememberedChat();
    const lastChat = chats.find((chat) => chat.id === lastChatId);

    if (lastChat) {
        await openChat(lastChat.id);
    } else {
        startNewChat();
    }
}

start();