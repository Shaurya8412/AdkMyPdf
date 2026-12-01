const TOKEN_KEY = "askmypdf_token";
let token = localStorage.getItem(TOKEN_KEY);
let selectedDocId = null;
let documentsCache = [];
let sourceCounter = 0;

const $ = (id) => document.getElementById(id);

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}

async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (token) headers["Authorization"] = "Bearer " + token;
  return fetch(path, Object.assign({}, options, { headers }));
}

async function apiJson(path, options = {}) {
  const res = await api(path, options);
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  if (!res.ok) {
    const msg = (data && data.detail) ? data.detail : "Request failed (" + res.status + ")";
    throw new Error(msg);
  }
  return data;
}

function setLoggedIn(email) {
  $("userEmail").textContent = "";
  $("loginBtn").classList.add("hidden");
  $("logoutBtn").classList.remove("hidden");
}

function setLoggedOut() {
  $("userEmail").textContent = "";
  $("loginBtn").classList.remove("hidden");
  $("logoutBtn").classList.add("hidden");
  documentsCache = [];
  selectedDocId = null;
  renderDocuments();
  updateScope();
}

async function fetchMe() {
  const me = await apiJson("/auth/me");
  setLoggedIn(me.email);
  await loadDocuments();
}

async function doLogin(email, password) {
  const form = new FormData();
  form.append("username", email);
  form.append("password", password);
  const res = await fetch("/auth/login", { method: "POST", body: form });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error((data && data.detail) || "Login failed");
  token = data.access_token;
  localStorage.setItem(TOKEN_KEY, token);
  await fetchMe();
}

function openModal() { $("authModal").classList.remove("hidden"); }
function closeModalFn() { $("authModal").classList.add("hidden"); }

function showLoginTab() {
  $("loginForm").classList.remove("hidden");
  $("registerForm").classList.add("hidden");
  $("showLoginBtn").className = "px-3 py-1 rounded-lg text-sm bg-[#2d4c3e] text-white font-medium";
  $("showRegisterBtn").className = "px-3 py-1 rounded-lg text-sm bg-[#e3ebe0] text-slate-700 font-medium";
}

function showRegisterTab() {
  $("registerForm").classList.remove("hidden");
  $("loginForm").classList.add("hidden");
  $("showRegisterBtn").className = "px-3 py-1 rounded-lg text-sm bg-[#2d4c3e] text-white font-medium";
  $("showLoginBtn").className = "px-3 py-1 rounded-lg text-sm bg-[#e3ebe0] text-slate-700 font-medium";
}

async function loadDocuments() {
  if (!token) return;
  try {
    documentsCache = await apiJson("/documents");
    renderDocuments();
  } catch (e) {
    $("docError").textContent = e.message;
  }
}

function docName(doc) {
  return doc.original_filename || doc.filename || "Untitled";
}

function renderDocuments() {
  const list = $("docList");
  list.innerHTML = "";
  if (!token) {
    list.innerHTML = '<p class="text-sm text-slate-400">Login to see your documents.</p>';
    return;
  }
  if (documentsCache.length === 0) {
    list.innerHTML = '<p class="text-sm text-slate-400">No documents yet. Upload a PDF above.</p>';
    return;
  }
  documentsCache.forEach((doc) => {
    const item = document.createElement("div");
    const selected = doc.id === selectedDocId;
    item.className = "border rounded-lg p-3 cursor-pointer " + (selected ? "border-[#2d4c3e] bg-[#e6eee4]/90" : "border-[#cbd6c8] bg-white/60 hover:border-[#3e6654]");
    item.innerHTML =
      '<div class="flex items-center justify-between gap-2">' +
      '<div class="uiverse-doc-badge ' + (selected ? 'uiverse-doc-badge-active' : '') + ' flex-1 min-w-0" title="' + escapeHtml(docName(doc)) + '">' +
        '📄 ' + escapeHtml(docName(doc)) +
      '</div>' +
      '<button data-delete="' + doc.id + '" class="uiverse-del-btn" title="Delete">' +
        '<svg viewBox="0 0 448 512" class="uiverse-del-icon"><path d="M135.2 17.7L128 32H32C14.3 32 0 46.3 0 64S14.3 96 32 96H416c17.7 0 32-14.3 32-32s-14.3-32-32-32H320l-7.2-14.3C307.4 6.8 296.3 0 284.2 0H163.8c-12.1 0-23.2 6.8-28.6 17.7zM416 128H32L53.2 467c1.6 25.3 22.6 45 47.9 45H346.9c25.3 0 46.3-19.7 47.9-45L416 128z"></path></svg>' +
      '</button>' +
      "</div>" +
      '<p class="text-xs text-slate-500 mt-1">' + doc.page_count + " pages · " + doc.chunk_count + " chunks</p>" +
      '<button data-summary="' + doc.id + '" class="mt-2 text-xs bg-[#e6eee4] hover:bg-[#d7e5d4] text-[#1f3b2e] border border-[#bfd0bc] rounded-full px-3 py-1">Summary</button>' +
      '<div data-summary-box="' + doc.id + '" class="hidden">' +
      (doc.summary
        ? '<p class="text-xs text-slate-600 mt-2 whitespace-pre-wrap">' + escapeHtml(doc.summary) + "</p>"
        : '<p class="text-xs text-slate-400 mt-2">No summary for this document yet. Re-upload it to create one.</p>') +
      "</div>";
    item.addEventListener("click", () => {
      selectedDocId = selected ? null : doc.id;
      renderDocuments();
      updateScope();
    });
    const sumBtn = item.querySelector("[data-summary]");
    const sumBox = item.querySelector("[data-summary-box]");
    sumBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      sumBox.classList.toggle("hidden");
    });
    list.appendChild(item);
  });
  list.querySelectorAll("[data-delete]").forEach((btn) => {
    btn.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      const id = Number(btn.getAttribute("data-delete"));
      if (!confirm("Delete this document?")) return;
      try {
        await apiJson("/documents/" + id, { method: "DELETE" });
        if (selectedDocId === id) selectedDocId = null;
        await loadDocuments();
        updateScope();
      } catch (e) {
        $("docError").textContent = e.message;
      }
    });
  });
}

function updateScope() {
  const doc = documentsCache.find((d) => d.id === selectedDocId);
  $("chatScope").textContent = "Chatting with: " + (doc ? docName(doc) : "all documents");
}

function uploadFile(file) {
  if (!token) { openModal(); return; }
  if (!file) return;
  $("docError").textContent = "";
  $("uploadWrap").classList.remove("hidden");
  $("uploadBar").style.width = "0%";
  $("uploadStatus").textContent = "Uploading " + file.name + "...";
  const form = new FormData();
  form.append("file", file);
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/documents");
  xhr.setRequestHeader("Authorization", "Bearer " + token);
  xhr.upload.addEventListener("progress", (e) => {
    if (e.lengthComputable) {
      const pct = Math.round((e.loaded / e.total) * 100);
      $("uploadBar").style.width = pct + "%";
      $("uploadStatus").textContent = pct === 100 ? "Processing on server, please wait..." : "Uploading... " + pct + "%";
    }
  });
  xhr.addEventListener("load", async () => {
    $("uploadWrap").classList.add("hidden");
    if (xhr.status === 201) {
      await loadDocuments();
    } else {
      let msg = "Upload failed (" + xhr.status + ")";
      try { msg = JSON.parse(xhr.responseText).detail || msg; } catch (e) {}
      $("docError").textContent = msg;
    }
  });
  xhr.addEventListener("error", () => {
    $("uploadWrap").classList.add("hidden");
    $("docError").textContent = "Upload failed. Check your connection.";
  });
  xhr.send(form);
}

function addMessage(role, html) {
  const wrap = document.createElement("div");
  if (role === "user") {
    wrap.className = "flex justify-end";
    wrap.innerHTML = '<div class="bg-[#2d4c3e] text-white rounded-2xl rounded-br-sm px-4 py-2 max-w-[80%] text-sm whitespace-pre-wrap shadow-sm">' + html + "</div>";
  } else {
    wrap.className = "flex justify-start";
    wrap.innerHTML = '<div class="bg-white/85 border border-[#d6e0d4] rounded-2xl rounded-bl-sm px-4 py-2 max-w-[85%] text-sm shadow-sm">' + html + "</div>";
  }
  $("chatMessages").appendChild(wrap);
  $("chatMessages").scrollTop = $("chatMessages").scrollHeight;
  return wrap;
}

function renderAnswer(data) {
  let html = '<div class="whitespace-pre-wrap">' + escapeHtml(data.answer) + "</div>";
  if (data.note) {
    html += '<p class="text-xs text-slate-500 italic mt-2">' + escapeHtml(data.note) + "</p>";
  }
  if (data.grounded && data.sources && data.sources.length > 0) {
    html += '<div class="flex flex-wrap gap-1.5 mt-2">';
    data.sources.forEach((s) => {
      sourceCounter += 1;
      const pid = "src-" + sourceCounter;
      html += '<button data-src="' + pid + '" class="bg-white/90 border border-[#7ea18e] text-[#1f3b2e] hover:bg-[#e6eee4] rounded-full px-2.5 py-0.5 text-xs">📄 ' + escapeHtml(s.filename) + " · page " + s.page_number + "</button>";
      html += '<div id="' + pid + '" class="hidden w-full bg-white border rounded-lg p-2 text-xs whitespace-pre-wrap mt-1">' + escapeHtml(s.text) + "</div>";
    });
    html += "</div>";
  }
  if (data.skipped_document_ids && data.skipped_document_ids.length > 0) {
    html += '<p class="text-xs text-amber-600 mt-2">Some documents could not be searched and were skipped.</p>';
  }
  const bubble = addMessage("assistant", html);
  bubble.querySelectorAll("[data-src]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById(btn.getAttribute("data-src")).classList.toggle("hidden");
    });
  });
}

function loaderHtml(text = "Thinking...") {
  return (
    '<div class="flex flex-col items-center justify-center py-2">' +
      '<div class="uiverse-loader">' +
        '<div class="uiverse-circle"></div>' +
        '<div class="uiverse-circle"></div>' +
        '<div class="uiverse-circle"></div>' +
        '<div class="uiverse-shadow"></div>' +
        '<div class="uiverse-shadow"></div>' +
        '<div class="uiverse-shadow"></div>' +
      '</div>' +
      (text ? '<span class="text-xs text-slate-400 mt-2 font-medium">' + escapeHtml(text) + '</span>' : '') +
    '</div>'
  );
}

async function sendChat(question) {
  addMessage("user", escapeHtml(question));
  const thinking = addMessage("assistant", loaderHtml("Thinking..."));
  const body = { question: question, top_k: 5 };
  if (selectedDocId) body.document_id = selectedDocId;
  try {
    const data = await apiJson("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    thinking.remove();
    renderAnswer(data);
  } catch (e) {
    thinking.remove();
    addMessage("assistant", '<span class="text-red-600">' + escapeHtml(e.message) + "</span>");
  }
}

async function runSearch(query) {
  const box = $("searchResults");
  box.innerHTML = loaderHtml("Searching inside your PDFs...");
  const body = { query: query, top_k: 8 };
  if (selectedDocId) body.document_id = selectedDocId;
  try {
    const data = await apiJson("/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    if (!data.results || data.results.length === 0) {
      box.innerHTML = '<p class="text-sm text-slate-400">No matching text found.</p>';
      return;
    }
    box.innerHTML = "";
    data.results.forEach((r) => {
      const card = document.createElement("div");
      card.className = "border border-[#cbd6c8] bg-white/75 rounded-lg p-3";
      const pct = Math.round(r.score * 100);
      card.innerHTML =
        '<div class="flex justify-between text-xs text-slate-500 mb-1">' +
        "<span>📄 " + escapeHtml(r.filename) + " · page " + r.page_number + "</span>" +
        "<span>" + pct + "% match</span></div>" +
        '<p class="text-sm whitespace-pre-wrap">' + escapeHtml(r.text) + "</p>";
      box.appendChild(card);
    });
    if (data.skipped_document_ids && data.skipped_document_ids.length > 0) {
      box.innerHTML += '<p class="text-xs text-amber-600">Some documents could not be searched and were skipped.</p>';
    }
  } catch (e) {
    box.innerHTML = '<p class="text-sm text-red-600">' + escapeHtml(e.message) + "</p>";
  }
}

function showTab(which) {
  const chat = which === "chat";
  $("chatPanel").classList.toggle("hidden", !chat);
  $("searchPanel").classList.toggle("hidden", chat);
  $("searchPanel").classList.toggle("flex", !chat);
  $("tabChatBtn").className = "px-4 py-1.5 rounded-lg text-sm font-medium " + (chat ? "bg-[#2d4c3e] text-white shadow-sm" : "bg-[#e3ebe0]/90 text-slate-700");
  $("tabSearchBtn").className = "px-4 py-1.5 rounded-lg text-sm font-medium " + (!chat ? "bg-[#2d4c3e] text-white shadow-sm" : "bg-[#e3ebe0]/90 text-slate-700");
}

$("loginBtn").addEventListener("click", openModal);
$("closeModal").addEventListener("click", closeModalFn);
$("showLoginBtn").addEventListener("click", showLoginTab);
$("showRegisterBtn").addEventListener("click", showRegisterTab);
$("logoutBtn").addEventListener("click", () => {
  token = null;
  localStorage.removeItem(TOKEN_KEY);
  setLoggedOut();
});

$("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("loginError").textContent = "";
  try {
    await doLogin($("loginEmail").value, $("loginPassword").value);
    closeModalFn();
  } catch (err) {
    $("loginError").textContent = err.message;
  }
});

$("registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("regError").textContent = "";
  const email = $("regEmail").value;
  const password = $("regPassword").value;
  try {
    await apiJson("/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: email, password: password })
    });
    await doLogin(email, password);
    closeModalFn();
  } catch (err) {
    $("regError").textContent = err.message;
  }
});

$("dropZone").addEventListener("click", () => $("fileInput").click());
$("fileInput").addEventListener("change", (e) => {
  uploadFile(e.target.files[0]);
  e.target.value = "";
});
$("dropZone").addEventListener("dragover", (e) => {
  e.preventDefault();
  $("dropZone").classList.add("border-[#2d4c3e]");
});
$("dropZone").addEventListener("dragleave", () => $("dropZone").classList.remove("border-[#2d4c3e]"));
$("dropZone").addEventListener("drop", (e) => {
  e.preventDefault();
  $("dropZone").classList.remove("border-[#2d4c3e]");
  if (e.dataTransfer.files.length > 0) uploadFile(e.dataTransfer.files[0]);
});

$("tabChatBtn").addEventListener("click", () => showTab("chat"));
$("tabSearchBtn").addEventListener("click", () => showTab("search"));

$("chatForm").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!token) { openModal(); return; }
  const q = $("chatInput").value.trim();
  if (!q) return;
  $("chatInput").value = "";
  sendChat(q);
});

$("searchForm").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!token) { openModal(); return; }
  const q = $("searchInput").value.trim();
  if (!q) return;
  runSearch(q);
});

function showApp() {
  const landing = $("landingView");
  const workspace = $("appWorkspace");
  if (landing) landing.classList.add("hidden");
  if (workspace) workspace.classList.remove("hidden");
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function showLanding() {
  const landing = $("landingView");
  const workspace = $("appWorkspace");
  if (landing) landing.classList.remove("hidden");
  if (workspace) workspace.classList.add("hidden");
  window.scrollTo({ top: 0, behavior: "smooth" });
}

window.showApp = showApp;
window.showLanding = showLanding;

const enterBtn = $("enterAppBtn");
if (enterBtn) {
  enterBtn.addEventListener("click", showApp);
}

if (token) {
  fetchMe().catch(() => {
    token = null;
    localStorage.removeItem(TOKEN_KEY);
    setLoggedOut();
  });
} else {
  setLoggedOut();
}