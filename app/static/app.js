const TOKEN_KEY = "askmypdf_token";
let token = localStorage.getItem(TOKEN_KEY);
let selectedDocId = null;
let documentsCache = [];
let sourceCounter = 0;

const $ = (id) => document.getElementById(id);

function docIconSvg() {
  return (
    '<svg class="w-3.5 h-3.5 shrink-0 text-[#2d4c3e]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>' +
      '<polyline points="14 2 14 8 20 8"></polyline>' +
      '<line x1="16" y1="13" x2="8" y2="13"></line>' +
      '<line x1="16" y1="17" x2="8" y2="17"></line>' +
    "</svg>"
  );
}

function copyIconSvg() {
  return (
    '<svg class="w-3.5 h-3.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>' +
      '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>' +
    "</svg>"
  );
}

function checkIconSvg() {
  return (
    '<svg class="w-3.5 h-3.5 shrink-0 text-[#2d4c3e]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<polyline points="20 6 9 17 4 12"></polyline>' +
    "</svg>"
  );
}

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
  renderChatEmptyState();
}

function setLoggedOut() {
  $("userEmail").textContent = "";
  $("loginBtn").classList.remove("hidden");
  $("logoutBtn").classList.add("hidden");
  documentsCache = [];
  selectedDocId = null;
  renderDocuments();
  updateScope();
  renderChatEmptyState();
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

function openModal() {
  const modal = $("authModal");
  modal.classList.remove("hidden");
  modal.setAttribute("data-open", "false");
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      modal.setAttribute("data-open", "true");
    });
  });
  const isLogin = !$("loginForm").classList.contains("hidden");
  setTimeout(() => {
    const target = isLogin ? $("loginEmail") : $("regEmail");
    if (target) target.focus();
  }, 50);
}

function closeModalFn() {
  const modal = $("authModal");
  if (modal.classList.contains("hidden")) return;
  modal.setAttribute("data-open", "false");
  setTimeout(() => {
    if (modal.getAttribute("data-open") === "false") {
      modal.classList.add("hidden");
    }
  }, 200);
}

function showLoginTab() {
  $("loginForm").classList.remove("hidden");
  $("registerForm").classList.add("hidden");
  $("showLoginBtn").className = "pressable px-3.5 py-1.5 rounded-lg text-sm bg-[#2d4c3e] text-white font-medium";
  $("showRegisterBtn").className = "pressable px-3.5 py-1.5 rounded-lg text-sm bg-[#dbe4d7] text-[#1a2620] hover:bg-[#cdd9c8] font-medium";
  $("showLoginBtn").setAttribute("aria-selected", "true");
  $("showRegisterBtn").setAttribute("aria-selected", "false");
  $("loginEmail").focus();
}

function showRegisterTab() {
  $("registerForm").classList.remove("hidden");
  $("loginForm").classList.add("hidden");
  $("showRegisterBtn").className = "pressable px-3.5 py-1.5 rounded-lg text-sm bg-[#2d4c3e] text-white font-medium";
  $("showLoginBtn").className = "pressable px-3.5 py-1.5 rounded-lg text-sm bg-[#dbe4d7] text-[#1a2620] hover:bg-[#cdd9c8] font-medium";
  $("showRegisterBtn").setAttribute("aria-selected", "true");
  $("showLoginBtn").setAttribute("aria-selected", "false");
  $("regEmail").focus();
}

async function loadDocuments() {
  if (!token) return;
  try {
    documentsCache = await apiJson("/documents");
    renderDocuments();
    renderChatEmptyState();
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
    list.innerHTML = '<p class="text-sm text-[#44554b]">Login to view and manage your PDFs.</p>';
    return;
  }
  if (documentsCache.length === 0) {
    list.innerHTML = '<p class="text-sm text-[#44554b]">No documents yet. Drop a PDF above to start.</p>';
    return;
  }
  documentsCache.forEach((doc) => {
    const item = document.createElement("div");
    const selected = doc.id === selectedDocId;
    const name = docName(doc);
    item.className =
      "pressable rounded-xl p-2.5 cursor-pointer transition-colors " +
      (selected
        ? "bg-[#dfe8dc]/90 ring-1 ring-[#2d4c3e]/45 shadow-sm"
        : "border-b border-[#b9c8b4]/60 last:border-b-0 hover:bg-[#f2f6ef]/55");
    item.innerHTML =
      '<div class="flex items-center justify-between gap-2 min-w-0">' +
      '<div class="uiverse-doc-badge ' + (selected ? 'uiverse-doc-badge-active' : '') + ' flex-1 min-w-0" title="' + escapeHtml(name) + '">' +
        docIconSvg() +
        '<span class="truncate">' + escapeHtml(name) + '</span>' +
      '</div>' +
      '<button type="button" data-delete="' + doc.id + '" class="uiverse-del-btn" aria-label="Delete ' + escapeHtml(name) + '" title="Delete">' +
        '<svg viewBox="0 0 448 512" class="uiverse-del-icon" aria-hidden="true"><path d="M135.2 17.7L128 32H32C14.3 32 0 46.3 0 64S14.3 96 32 96H416c17.7 0 32-14.3 32-32s-14.3-32-32-32H320l-7.2-14.3C307.4 6.8 296.3 0 284.2 0H163.8c-12.1 0-23.2 6.8-28.6 17.7zM416 128H32L53.2 467c1.6 25.3 22.6 45 47.9 45H346.9c25.3 0 46.3-19.7 47.9-45L416 128z"></path></svg>' +
      '</button>' +
      "</div>" +
      '<div data-confirm-box="' + doc.id + '" class="hidden mt-2.5 flex items-center justify-between gap-2 rounded-lg bg-[#f7ece9] border border-[#dbaea5] px-2.5 py-1.5 text-xs">' +
        '<span class="text-[#7f3424] font-medium">Delete permanently?</span>' +
        '<div class="flex items-center gap-1.5 shrink-0">' +
          '<button type="button" data-confirm-cancel="' + doc.id + '" class="pressable px-2 py-0.5 rounded bg-[#f4f7f1] border border-[#b9c8b4] text-[#1a2620] hover:bg-[#e8eee5] font-medium">Cancel</button>' +
          '<button type="button" data-confirm-ok="' + doc.id + '" class="pressable px-2 py-0.5 rounded bg-[#a74d39] text-white hover:bg-[#8f3e2c] font-medium">Delete</button>' +
        "</div>" +
      "</div>" +
      '<p class="text-xs text-[#44554b] mt-1.5 tabular-nums">' + doc.page_count + " pages &middot; " + doc.chunk_count + " chunks</p>" +
      '<button type="button" data-summary="' + doc.id + '" aria-expanded="false" class="pressable mt-2 text-xs bg-[#dde6da] hover:bg-[#cfdccb] text-[#1f3b2e] border border-[#b2c2ae] rounded-full px-3 py-1 font-medium">Summary</button>' +
      '<div data-summary-box="' + doc.id + '" class="hidden">' +
      (doc.summary
        ? '<p class="text-xs text-[#2f3d35] mt-2 leading-relaxed whitespace-pre-wrap">' + escapeHtml(doc.summary) + "</p>"
        : '<p class="text-xs text-[#44554b] mt-2">No summary for this document yet. Re-upload it to create one.</p>') +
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
      const willOpen = sumBox.classList.contains("hidden");
      sumBox.classList.toggle("hidden");
      sumBtn.setAttribute("aria-expanded", String(willOpen));
      sumBtn.textContent = willOpen ? "Hide summary" : "Summary";
    });
    const delBtn = item.querySelector("[data-delete]");
    const confirmBox = item.querySelector("[data-confirm-box]");
    const cancelBtn = item.querySelector("[data-confirm-cancel]");
    const okBtn = item.querySelector("[data-confirm-ok]");
    delBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      confirmBox.classList.toggle("hidden");
    });
    cancelBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      confirmBox.classList.add("hidden");
    });
    okBtn.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      okBtn.disabled = true;
      okBtn.textContent = "Deleting...";
      try {
        await apiJson("/documents/" + doc.id, { method: "DELETE" });
        if (selectedDocId === doc.id) selectedDocId = null;
        await loadDocuments();
        updateScope();
      } catch (e) {
        confirmBox.classList.add("hidden");
        okBtn.disabled = false;
        okBtn.textContent = "Delete";
        $("docError").textContent = e.message;
      }
    });
    list.appendChild(item);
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

function renderChatEmptyState() {
  const box = $("chatMessages");
  if (!box) return;
  const hasRealMessages = box.querySelector("[data-chat-msg]") !== null;
  if (hasRealMessages) return;

  let heading = "Ask grounded questions across your PDFs";
  let sub = "Every answer cites exact page excerpts so you can verify every claim.";
  if (!token) {
    heading = "Sign in to start asking questions";
    sub = "Log in or create an account, upload a PDF, and inspect page-level citations.";
  } else if (documentsCache.length === 0) {
    heading = "Upload your first PDF on the left";
    sub = "Once indexed, ask specific questions or request a high-level summary.";
  }

  const starters = [
    "What is this document about?",
    "Summarize the key takeaways",
    "What conclusions or risks are mentioned?"
  ];

  box.innerHTML =
    '<div id="chatEmptyState" class="h-full min-h-[260px] flex flex-col items-center justify-center text-center px-4 py-8">' +
      '<div class="w-10 h-10 rounded-xl bg-[#dbe4d7] border border-[#b2c2ae] flex items-center justify-center mb-3">' +
        docIconSvg() +
      "</div>" +
      '<p class="font-serif text-2xl text-[#1a2620] tracking-[-0.01em]">' + escapeHtml(heading) + "</p>" +
      '<p class="font-serif text-sm sm:text-base text-[#3c4d43] max-w-[46ch] mt-1.5 leading-relaxed text-pretty">' + escapeHtml(sub) + "</p>" +
      '<div class="flex flex-wrap justify-center gap-2 mt-5">' +
        starters.map((q) =>
          '<button type="button" data-starter="' + escapeHtml(q) + '" class="pressable text-xs bg-[#f2f6ef]/85 hover:bg-[#dde6da] text-[#1f3b2e] border border-[#b2c2ae] hover:border-[#2d4c3e] rounded-full px-3.5 py-1.5 font-medium">' +
            escapeHtml(q) +
          "</button>"
        ).join("") +
      "</div>" +
    "</div>";

  box.querySelectorAll("[data-starter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const q = btn.getAttribute("data-starter");
      $("chatInput").value = q;
      $("chatInput").focus();
      if (token && documentsCache.length > 0) {
        $("chatInput").value = "";
        sendChat(q);
      }
    });
  });
}

function addMessage(role, html) {
  const empty = $("chatEmptyState");
  if (empty) empty.remove();
  const wrap = document.createElement("div");
  wrap.setAttribute("data-chat-msg", role);
  if (role === "user") {
    wrap.className = "flex justify-end msg-enter";
    wrap.innerHTML = '<div class="bg-[#2d4c3e] text-[#f4f7f2] rounded-2xl rounded-br-sm px-4 py-2.5 max-w-[82%] sm:max-w-[65ch] text-sm leading-relaxed whitespace-pre-wrap break-words shadow-sm">' + html + "</div>";
  } else {
    wrap.className = "flex justify-start msg-enter";
    wrap.innerHTML = '<div class="bg-[#f3f6f0]/90 border border-[#c3d1bf] text-[#1a2620] rounded-2xl rounded-bl-sm px-4 py-2.5 max-w-[90%] sm:max-w-[65ch] text-sm leading-relaxed break-words shadow-sm">' + html + "</div>";
  }
  $("chatMessages").appendChild(wrap);
  $("chatMessages").scrollTop = $("chatMessages").scrollHeight;
  return wrap;
}

function renderAnswer(data) {
  let html = '<div class="whitespace-pre-wrap leading-relaxed">' + escapeHtml(data.answer) + "</div>";
  if (data.note) {
    html += '<p class="text-xs text-[#44554b] italic mt-2">' + escapeHtml(data.note) + "</p>";
  }
  if (data.grounded && data.sources && data.sources.length > 0) {
    html += '<div class="flex flex-wrap gap-1.5 mt-2.5">';
    data.sources.forEach((s) => {
      sourceCounter += 1;
      const pid = "src-" + sourceCounter;
      html +=
        '<button type="button" data-src="' + pid + '" aria-expanded="false" class="pressable inline-flex items-center gap-1.5 bg-[#e6eee4] border border-[#8ba896] text-[#1f3b2e] hover:border-[#a74d39] hover:bg-[#dce7d9] rounded-full px-2.5 py-1 text-xs font-medium tabular-nums">' +
          docIconSvg() +
          '<span>' + escapeHtml(s.filename) + " &middot; p." + s.page_number + "</span>" +
        "</button>";
      html += '<div id="' + pid + '" class="hidden w-full bg-[#e9efe7]/85 border border-[#b9c8b4] rounded-lg p-2.5 text-xs text-[#2f3d35] leading-relaxed whitespace-pre-wrap mt-1">' + escapeHtml(s.text) + "</div>";
    });
    html += "</div>";
  }
  if (data.skipped_document_ids && data.skipped_document_ids.length > 0) {
    html += '<p class="text-xs text-amber-800 mt-2 font-medium">Some documents could not be searched and were skipped.</p>';
  }
  html +=
    '<div class="mt-2 flex justify-end">' +
      '<button type="button" data-copy-answer aria-label="Copy answer" class="pressable inline-flex items-center gap-1 text-xs text-[#44554b] hover:text-[#1a2620] px-2 py-1 rounded-md hover:bg-[#e3ebe0]/70 font-medium">' +
        copyIconSvg() +
        "<span>Copy</span>" +
      "</button>" +
    "</div>";
  const bubble = addMessage("assistant", html);
  const copyBtn = bubble.querySelector("[data-copy-answer]");
  if (copyBtn && navigator.clipboard) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(data.answer);
        copyBtn.innerHTML = checkIconSvg() + "<span>Copied</span>";
        setTimeout(() => {
          copyBtn.innerHTML = copyIconSvg() + "<span>Copy</span>";
        }, 1800);
      } catch (e) {}
    });
  } else if (copyBtn) {
    copyBtn.classList.add("hidden");
  }
  bubble.querySelectorAll("[data-src]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.getAttribute("data-src"));
      const willOpen = target.classList.contains("hidden");
      target.classList.toggle("hidden");
      btn.setAttribute("aria-expanded", String(willOpen));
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
      (text ? '<span class="text-xs text-[#44554b] mt-2 font-medium">' + escapeHtml(text) + '</span>' : '') +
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
      box.innerHTML = '<p class="text-sm text-[#44554b]">No matching text found.</p>';
      return;
    }
    box.innerHTML = "";
    data.results.forEach((r, idx) => {
      const card = document.createElement("div");
      card.className = "msg-enter border border-[#c3d1bf] bg-[#f3f6f0]/85 rounded-xl p-3.5 shadow-sm";
      card.style.animationDelay = Math.min(idx * 35, 160) + "ms";
      const pct = Math.round(r.score * 100);
      card.innerHTML =
        '<div class="flex justify-between items-center gap-2 text-xs text-[#44554b] mb-1.5">' +
        '<span class="inline-flex items-center gap-1.5 font-medium text-[#1f3b2e] min-w-0 truncate">' + docIconSvg() + '<span class="truncate">' + escapeHtml(r.filename) + " &middot; page " + r.page_number + "</span></span>" +
        '<span class="shrink-0 tabular-nums font-semibold text-[#a74d39]">' + pct + "% match</span></div>" +
        '<p class="text-sm text-[#1a2620] leading-relaxed max-w-[65ch] whitespace-pre-wrap break-words">' + escapeHtml(r.text) + "</p>";
      box.appendChild(card);
    });
    if (data.skipped_document_ids && data.skipped_document_ids.length > 0) {
      box.innerHTML += '<p class="text-xs text-amber-800 font-medium">Some documents could not be searched and were skipped.</p>';
    }
  } catch (e) {
    box.innerHTML = '<p class="text-sm text-red-700 font-medium">' + escapeHtml(e.message) + "</p>";
  }
}

function showTab(which) {
  const chat = which === "chat";
  $("chatPanel").classList.toggle("hidden", !chat);
  $("searchPanel").classList.toggle("hidden", chat);
  $("searchPanel").classList.toggle("flex", !chat);
  const indicator = $("tabIndicator");
  if (indicator) {
    indicator.style.transform = chat ? "translateX(0%)" : "translateX(100%)";
  }
  $("tabChatBtn").className = "pressable relative z-10 px-4 py-1.5 rounded-lg text-sm font-medium " + (chat ? "text-white" : "text-[#1a2620]");
  $("tabSearchBtn").className = "pressable relative z-10 px-4 py-1.5 rounded-lg text-sm font-medium " + (!chat ? "text-white" : "text-[#1a2620]");
  $("tabChatBtn").setAttribute("aria-selected", String(chat));
  $("tabSearchBtn").setAttribute("aria-selected", String(!chat));
  if (chat) {
    $("chatInput").focus();
  } else {
    $("searchInput").focus();
  }
}

$("loginBtn").addEventListener("click", openModal);
$("closeModal").addEventListener("click", closeModalFn);
$("authModal").addEventListener("click", (e) => {
  if (e.target === $("authModal")) closeModalFn();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("authModal").classList.contains("hidden")) {
    closeModalFn();
  }
});
$("showLoginBtn").addEventListener("click", showLoginTab);
$("showRegisterBtn").addEventListener("click", showRegisterTab);
$("logoutBtn").addEventListener("click", () => {
  token = null;
  localStorage.removeItem(TOKEN_KEY);
  $("chatMessages").innerHTML = "";
  $("searchResults").innerHTML = "";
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
$("dropZone").addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    $("fileInput").click();
  }
});
$("fileInput").addEventListener("change", (e) => {
  uploadFile(e.target.files[0]);
  e.target.value = "";
});
$("dropZone").addEventListener("dragover", (e) => {
  e.preventDefault();
  $("dropZone").classList.add("border-[#a74d39]");
});
$("dropZone").addEventListener("dragleave", () => $("dropZone").classList.remove("border-[#a74d39]"));
$("dropZone").addEventListener("drop", (e) => {
  e.preventDefault();
  $("dropZone").classList.remove("border-[#a74d39]");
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