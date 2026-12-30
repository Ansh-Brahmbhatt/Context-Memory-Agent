const $ = (selector) => document.querySelector(selector);
let currentConversationId = null;
let busy = false;
let toastTimer;
let accessRequired = false;
let accessPassword = sessionStorage.getItem("cma_access_password") || "";
let accessResolver = null;

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (accessPassword) headers["X-App-Password"] = accessPassword;
  let response = await fetch(path, { credentials: "same-origin", ...options, headers });
  if (response.status === 401 && accessRequired && path !== "/api/unlock") {
    accessPassword = "";
    sessionStorage.removeItem("cma_access_password");
    await requestAccess();
    headers["X-App-Password"] = accessPassword;
    response = await fetch(path, { credentials: "same-origin", ...options, headers });
  }
  const payload = response.status === 204 ? null : await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `Request failed (${response.status})`);
  return payload;
}

function requestAccess() {
  if (accessPassword) return Promise.resolve();
  $("#access-gate").classList.remove("hidden");
  $("#access-password").focus();
  return new Promise((resolve) => { accessResolver = resolve; });
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
}

function escapeText(value) {
  return String(value ?? "");
}

function addMessage(role, content, meta = "") {
  const wrapper = document.createElement("article");
  wrapper.className = `message ${role}`;
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = role === "user" ? "A" : "✳";
  const body = document.createElement("div");
  body.className = "message-body";
  const label = document.createElement("div");
  label.className = "message-role";
  label.textContent = role === "user" ? "You" : "Context Memory Agent";
  const text = document.createElement("div");
  text.className = "message-content";
  text.textContent = escapeText(content);
  body.append(label, text);
  if (meta) {
    const metadata = document.createElement("div");
    metadata.className = "message-meta";
    metadata.textContent = meta;
    body.append(metadata);
  }
  wrapper.append(avatar, body);
  $("#messages").append(wrapper);
  $("#chat-scroll").scrollTop = $("#chat-scroll").scrollHeight;
}


function renderStats(stats = {}) {
  $("#stat-model").textContent = `${stats.provider || "?"} / ${stats.model || "?"}`;
  $("#stat-latency").textContent = stats.latency_ms == null ? "?" : `${(stats.latency_ms / 1000).toFixed(2)} s`;
  const tokens = stats.prompt_tokens == null && stats.completion_tokens == null
    ? "Unavailable" : `${stats.prompt_tokens ?? "?"} / ${stats.completion_tokens ?? "?"}`;
  $("#stat-tokens").textContent = tokens;
  $("#stat-memories").textContent = `${stats.memories_retrieved ?? 0} retrieved · +${stats.memories_added ?? 0} / ~${stats.memories_updated ?? 0}`;
  $("#stat-agents").textContent = Array.isArray(stats.agents_invoked) && stats.agents_invoked.length
    ? stats.agents_invoked.join(" → ") : "Not reported";
}

function showChat() {
  $("#welcome-screen").classList.add("hidden");
  $("#messages").classList.remove("hidden");
}

function setBusy(value) {
  busy = value;
  $("#send-button").disabled = value;
  $("#typing-indicator").classList.toggle("hidden", !value);
  if (value) $("#chat-scroll").scrollTop = $("#chat-scroll").scrollHeight;
}

async function loadStatus() {
  try {
    const status = await api("/api/status");
    accessRequired = Boolean(status.access_required);
    if (accessRequired && !accessPassword) await requestAccess();
    const pill = $("#api-status");
    if (status.llm_configured) {
      pill.classList.add("ready");
      pill.innerHTML = `<i></i> ${status.provider} ? ${status.model}`;
    } else {
      pill.classList.remove("ready");
      pill.innerHTML = "<i></i> API key needed";
      pill.title = "Configure the selected LLM provider on the server to enable AI responses.";
    }
  } catch (error) {
    console.error(error);
  }
}

async function loadConversations() {
  const items = await api("/api/conversations");
  const list = $("#conversation-list");
  list.replaceChildren();
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "empty-side";
    empty.textContent = "Your conversations will appear here.";
    list.append(empty);
    return;
  }
  items.forEach((item) => {
    const button = document.createElement("button");
    button.className = `conversation-item ${item.id === currentConversationId ? "active" : ""}`;
    button.textContent = item.title || "New conversation";
    button.title = item.title;
    button.addEventListener("click", () => openConversation(item.id, item.title));
    list.append(button);
  });
}

async function openConversation(id, title = "Assistant") {
  currentConversationId = id;
  const messages = await api(`/api/conversations/${encodeURIComponent(id)}/messages`);
  $("#messages").replaceChildren();
  $("#welcome-screen").classList.toggle("hidden", messages.length > 0);
  messages.forEach((item) => addMessage(item.role, item.content));
  $("#topbar-title").textContent = title;
  await loadConversations();
}

async function newConversation() {
  currentConversationId = null;
  $("#messages").replaceChildren();
  $("#welcome-screen").classList.remove("hidden");
  $("#topbar-title").textContent = "Assistant";
  $("#message-input").focus();
  await loadConversations();
}

async function sendMessage(message) {
  if (busy || !message.trim()) return;
  showChat();
  addMessage("user", message.trim());
  $("#message-input").value = "";
  $("#char-count").textContent = "0 / 4000";
  setBusy(true);
  try {
    const result = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ conversation_id: currentConversationId, message: message.trim() }),
    });
    currentConversationId = result.conversation_id;
    let meta = "";
    renderStats(result.stats);
    if (result.memories_added || result.memories_updated) {
      const parts = [];
      if (result.memories_added) parts.push(`${result.memories_added} memory saved`);
      if (result.memories_updated) parts.push(`${result.memories_updated} memory updated`);
      meta = parts.join(" · ");
    } else if (result.retrieved_memories?.length) {
      meta = `${result.retrieved_memories.length} relevant memories retrieved`;
    }
    addMessage("assistant", result.answer, meta);
    await Promise.all([loadConversations(), loadMemories()]);
    $("#topbar-title").textContent = "Assistant";
  } catch (error) {
    addMessage("assistant", `I couldn't complete that request. ${error.message}`);
    showToast(error.message);
  } finally {
    setBusy(false);
    $("#message-input").focus();
  }
}

async function loadMemories() {
  try {
    const memories = await api("/api/memories");
    $("#memory-count").textContent = memories.length;
    $("#active-memory-count").textContent = memories.length;
    const list = $("#memory-list");
    list.replaceChildren();
    if (!memories.length) {
      const empty = document.createElement("div");
      empty.className = "memory-empty";
      const symbol = document.createElement("span"); symbol.textContent = "✳";
      const title = document.createElement("strong"); title.textContent = "No memories yet";
      const copy = document.createElement("small"); copy.textContent = "Tell the assistant something worth remembering, or add it above.";
      empty.append(symbol, title, copy);
      list.append(empty);
      return;
    }
    memories.forEach((memory) => {
      const card = document.createElement("article"); card.className = "memory-card";
      const top = document.createElement("div"); top.className = "memory-card-top";
      const tag = document.createElement("span"); tag.className = "category-tag"; tag.textContent = memory.category;
      const actions = document.createElement("div"); actions.className = "memory-actions";
      const edit = document.createElement("button"); edit.textContent = "Edit"; edit.title = "Edit memory";
      edit.addEventListener("click", async () => {
        const revised = prompt("Edit this memory", memory.content);
        if (revised === null || !revised.trim() || revised.trim() === memory.content) return;
        try { await api(`/api/memories/${memory.id}`, { method: "PATCH", body: JSON.stringify({ content: revised.trim() }) }); await loadMemories(); showToast("Memory updated"); }
        catch (error) { showToast(error.message); }
      });
      const archive = document.createElement("button"); archive.textContent = "×"; archive.title = "Archive memory";
      archive.addEventListener("click", async () => {
        try { await api(`/api/memories/${memory.id}/archive`, { method: "POST", body: "{}" }); await loadMemories(); showToast("Memory archived"); }
        catch (error) { showToast(error.message); }
      });
      actions.append(edit, archive); top.append(tag, actions);
      const content = document.createElement("div"); content.className = "memory-content"; content.textContent = memory.content;
      const meta = document.createElement("div"); meta.className = "memory-card-meta";
      const importance = document.createElement("span"); importance.textContent = `Importance ${memory.importance}/5`;
      const date = document.createElement("span"); date.textContent = memory.updated_at ? new Date(memory.updated_at).toLocaleDateString() : "";
      meta.append(importance, date); card.append(top, content, meta); list.append(card);
    });
  } catch (error) { console.error(error); }
}

$("#access-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const candidate = $("#access-password").value;
  const result = await api("/api/unlock", { method: "POST", body: JSON.stringify({ password: candidate }) });
  if (!result.valid) {
    $("#access-error").textContent = "That password did not match. Try again.";
    return;
  }
  accessPassword = candidate;
  sessionStorage.setItem("cma_access_password", candidate);
  $("#access-error").textContent = "";
  $("#access-password").value = "";
  $("#access-gate").classList.add("hidden");
  if (accessResolver) { accessResolver(); accessResolver = null; }
  await Promise.all([loadConversations(), loadMemories()]);
});

$("#chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage($("#message-input").value);
});
$("#message-input").addEventListener("input", (event) => {
  $("#char-count").textContent = `${event.target.value.length} / 4000`;
  event.target.style.height = "auto";
  event.target.style.height = `${Math.min(event.target.scrollHeight, 140)}px`;
});
$("#message-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("#chat-form").requestSubmit(); }
});
$("#new-chat").addEventListener("click", newConversation);
$("#refresh-chats").addEventListener("click", loadConversations);
$("#reload-memories").addEventListener("click", loadMemories);
document.querySelectorAll(".suggestion").forEach((button) => button.addEventListener("click", () => sendMessage(button.dataset.prompt || "")));
$("#memory-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("#memory-input");
  if (!input.value.trim()) return;
  try {
    await api("/api/memories", { method: "POST", body: JSON.stringify({ content: input.value.trim(), category: "general", importance: 3 }) });
    input.value = ""; await loadMemories(); showToast("Memory saved");
  } catch (error) { showToast(error.message); }
});
$("#clear-data").addEventListener("click", async () => {
  if (!confirm("Delete all conversations and memories for this browser session? This cannot be undone.")) return;
  try {
    await api("/api/data", { method: "DELETE" });
    currentConversationId = null;
    $("#messages").replaceChildren();
    $("#welcome-screen").classList.remove("hidden");
    await Promise.all([loadConversations(), loadMemories()]);
    showToast("Session data deleted");
  } catch (error) { showToast(error.message); }
});

document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => {
  if (button.dataset.view === "memories") $("#memory-input").focus();
  else $("#message-input").focus();
}));

(async function init() {
  try {
    await loadStatus();
    await Promise.all([loadConversations(), loadMemories()]);
    $("#message-input").focus();
  } catch (error) {
    showToast("Could not initialise the workspace: " + error.message);
  }
})();
