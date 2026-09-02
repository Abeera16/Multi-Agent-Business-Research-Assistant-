(() => {
  "use strict";

  // ---------------------------------------------------------------------
  // DOM references
  // ---------------------------------------------------------------------
  const threadEl = document.getElementById("thread");
  const welcomeEl = document.getElementById("welcome");
  const composerEl = document.getElementById("composer");
  const inputEl = document.getElementById("composerInput");
  const sendBtn = document.getElementById("sendBtn");
  const hintEl = document.getElementById("composerHint");
  const connDot = document.getElementById("connDot");
  const connLabel = document.getElementById("connLabel");
  const modelLabel = document.getElementById("modelLabel");
  const pipelineEl = document.getElementById("pipeline");
  const topbarTitle = document.getElementById("topbarTitle");
  const confidenceBadge = document.getElementById("confidenceBadge");
  const sessionCompany = document.getElementById("sessionCompany");
  const sessionConfidence = document.getElementById("sessionConfidence");
  const sessionSources = document.getElementById("sessionSources");
  const newBriefBtn = document.getElementById("newBriefBtn");

  const NODE_ORDER = ["clarity", "research", "validator", "synthesise"];
  const pipelineSteps = {};
  NODE_ORDER.forEach((node) => {
    pipelineSteps[node] = pipelineEl.querySelector(`[data-node="${node}"]`);
  });

  marked.setOptions({ breaks: false, gfm: true });

  // ---------------------------------------------------------------------
  // State
  // ---------------------------------------------------------------------
  let socket = null;
  let awaitingClarification = false;
  let busy = false;
  let currentStatusLine = null;
  let reconnectDelay = 1000;

  // ---------------------------------------------------------------------
  // WebSocket lifecycle
  // ---------------------------------------------------------------------
  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${proto}://${location.host}/ws`);

    socket.addEventListener("open", () => {
      setConnection(true);
      reconnectDelay = 1000;
    });

    socket.addEventListener("close", () => {
      setConnection(false);
      setBusy(false);
      scheduleReconnect();
    });

    socket.addEventListener("error", () => {
      socket.close();
    });

    socket.addEventListener("message", (evt) => {
      let payload;
      try {
        payload = JSON.parse(evt.data);
      } catch {
        return;
      }
      handleServerEvent(payload);
    });
  }

  function scheduleReconnect() {
    setTimeout(connect, reconnectDelay);
    reconnectDelay = Math.min(reconnectDelay * 1.6, 10000);
  }

  function setConnection(isOnline) {
    connDot.classList.toggle("is-online", isOnline);
    connDot.classList.toggle("is-offline", !isOnline);
    connLabel.textContent = isOnline ? "Connected" : "Reconnecting…";
    if (isOnline && !busy) {
      setHint("Ask about a company to begin.", null);
    } else if (!isOnline) {
      setHint("Connection lost — reconnecting…", "error");
    }
  }

  // ---------------------------------------------------------------------
  // Server → client event handling
  // ---------------------------------------------------------------------
  function handleServerEvent(payload) {
    switch (payload.type) {
      case "session_started":
        setHint("Ask about a company to begin.", null);
        if (payload.model) modelLabel.textContent = `Groq · ${payload.model}`;
        break;

      case "progress_reset":
        resetPipeline();
        clearStatusLine();
        setPipelineActive("clarity");
        currentStatusLine = addStatusLine("Checking the request…");
        break;

      case "progress":
        onProgress(payload);
        break;

      case "clarification":
        clearStatusLine();
        setPipelineWaiting();
        awaitingClarification = true;
        addClarificationCard(payload.question);
        setBusy(false);
        setHint("Answer the question above to continue.", "waiting");
        inputEl.placeholder = "Type your answer…";
        inputEl.focus();
        break;

      case "answer":
        clearStatusLine();
        completePipeline();
        addBrief(payload);
        updateSessionInfo(payload);
        setBusy(false);
        setHint("Ask a follow-up, or start new research.", null);
        inputEl.placeholder = "Ask about a company — e.g. “Research Tesla”";
        break;

      case "error":
        clearStatusLine();
        addErrorCard(payload.message);
        setBusy(false);
        setHint("Something went wrong — try again.", "error");
        break;

      default:
        break;
    }
  }

  function onProgress(payload) {
    const node = payload.node;
    setPipelineDone(node);

    if (node === "research") {
      const bits = [];
      if (payload.attempt) bits.push(`attempt ${payload.attempt} of 3`);
      if (typeof payload.confidence === "number") {
        bits.push(`confidence ${payload.confidence.toFixed(1)}/10`);
      }
      if (typeof payload.sources_count === "number") {
        bits.push(`${payload.sources_count} source${payload.sources_count === 1 ? "" : "s"}`);
      }
      updateStatusLine(
        bits.length ? `Research complete — ${bits.join(" · ")}` : "Research complete"
      );
    } else if (node === "clarity") {
      updateStatusLine("Understood the request — starting research…");
    } else if (node === "validator") {
      updateStatusLine("Validated findings — drafting the brief…");
    } else if (node === "synthesise") {
      updateStatusLine("Brief ready.");
    }

    const next = NODE_ORDER[NODE_ORDER.indexOf(node) + 1];
    if (next) setPipelineActive(next);
  }

  // ---------------------------------------------------------------------
  // Pipeline (sidebar stepper)
  // ---------------------------------------------------------------------
  function resetPipeline() {
    NODE_ORDER.forEach((node) => pipelineSteps[node].removeAttribute("data-state"));
  }

  function setPipelineActive(node) {
    pipelineSteps[node].setAttribute("data-state", "active");
  }

  function setPipelineDone(node) {
    pipelineSteps[node].setAttribute("data-state", "done");
    const idx = NODE_ORDER.indexOf(node);
    // A loop back to "research" (validator → research retry) resets the
    // steps after it, since the pipeline is running again.
    NODE_ORDER.slice(idx + 1).forEach((later) =>
      pipelineSteps[later].removeAttribute("data-state")
    );
  }

  function setPipelineWaiting() {
    NODE_ORDER.forEach((node) => {
      if (pipelineSteps[node].getAttribute("data-state") === "active") {
        pipelineSteps[node].setAttribute("data-state", "waiting");
      }
    });
  }

  function completePipeline() {
    NODE_ORDER.forEach((node) => pipelineSteps[node].setAttribute("data-state", "done"));
  }

  // ---------------------------------------------------------------------
  // Chat rendering
  // ---------------------------------------------------------------------
  function hideWelcome() {
    if (welcomeEl) welcomeEl.remove();
  }

  function scrollToBottom() {
    threadEl.scrollTop = threadEl.scrollHeight;
  }

  function addUserMessage(text) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg msg--user";
    const bubble = document.createElement("div");
    bubble.className = "msg__bubble--user";
    bubble.textContent = text;
    row.appendChild(bubble);
    threadEl.appendChild(row);
    scrollToBottom();
  }

  function addStatusLine(text) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg msg--status";
    row.innerHTML = `
      <div class="status-line">
        <span class="status-line__spinner"></span>
        <span class="status-line__text"></span>
      </div>`;
    row.querySelector(".status-line__text").textContent = text;
    threadEl.appendChild(row);
    scrollToBottom();
    return row;
  }

  function updateStatusLine(text) {
    if (!currentStatusLine) {
      currentStatusLine = addStatusLine(text);
      return;
    }
    currentStatusLine.querySelector(".status-line__text").textContent = text;
    scrollToBottom();
  }

  function clearStatusLine() {
    if (currentStatusLine) {
      currentStatusLine.remove();
      currentStatusLine = null;
    }
  }

  function addClarificationCard(question) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg msg--status";
    row.innerHTML = `
      <div class="card--clarify">
        <div class="card__eyebrow">Clarification needed</div>
        <div class="card__body"></div>
      </div>`;
    row.querySelector(".card__body").textContent = question;
    threadEl.appendChild(row);
    scrollToBottom();
  }

  function addErrorCard(message) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg msg--status";
    row.innerHTML = `
      <div class="card--error">
        <div class="card__eyebrow">Something went wrong</div>
        <div class="card__body"></div>
      </div>`;
    row.querySelector(".card__body").textContent = message || "Unknown error.";
    threadEl.appendChild(row);
    scrollToBottom();
  }

  function confidenceTier(score) {
    if (typeof score !== "number") return null;
    if (score >= 7) return "high";
    if (score >= 4) return "mid";
    return "low";
  }

  function addBrief(payload) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg";

    const tier = confidenceTier(payload.confidence);
    const confidenceHtml =
      typeof payload.confidence === "number"
        ? `<span class="brief__confidence" data-tier="${tier}">${payload.confidence.toFixed(1)}/10 confidence</span>`
        : "";

    const sources = Array.isArray(payload.sources) ? payload.sources : [];
    const sourcesHtml = sources.length
      ? `<div class="brief__sources">
           <p class="brief__sources-title">Sources (${sources.length})</p>
           <ul class="brief__sources-list">
             ${sources
               .map(
                 (url, i) =>
                   `<li><span class="src-index">${i + 1}.</span><a href="${escapeAttr(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(url)}</a></li>`
               )
               .join("")}
           </ul>
         </div>`
      : "";

    row.innerHTML = `
      <div class="brief">
        <div class="brief__header">
          <span class="brief__title"></span>
          ${confidenceHtml}
        </div>
        <div class="brief__content"></div>
        ${sourcesHtml}
      </div>`;

    row.querySelector(".brief__title").textContent = payload.company || "Research brief";
    row.querySelector(".brief__content").innerHTML = marked.parse(payload.answer || "");

    threadEl.appendChild(row);
    scrollToBottom();
  }

  function updateSessionInfo(payload) {
    topbarTitle.textContent = payload.company || "New research";
    sessionCompany.textContent = payload.company || "—";
    sessionCompany.title = payload.company || "";

    if (typeof payload.confidence === "number") {
      const tier = confidenceTier(payload.confidence);
      sessionConfidence.textContent = `${payload.confidence.toFixed(1)} / 10`;
      confidenceBadge.hidden = false;
      confidenceBadge.textContent = `${payload.confidence.toFixed(1)}/10`;
      confidenceBadge.setAttribute("data-tier", tier);
    }

    const count = Array.isArray(payload.sources) ? payload.sources.length : 0;
    sessionSources.textContent = String(count);
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }
  function escapeAttr(str) {
    return escapeHtml(str).replace(/"/g, "&quot;");
  }

  // ---------------------------------------------------------------------
  // Composer
  // ---------------------------------------------------------------------
  function setHint(text, tone) {
    hintEl.textContent = text;
    if (tone) hintEl.setAttribute("data-tone", tone);
    else hintEl.removeAttribute("data-tone");
  }

  function setBusy(isBusy) {
    busy = isBusy;
    sendBtn.disabled = isBusy || inputEl.value.trim().length === 0;
    inputEl.disabled = isBusy;
  }

  function autoResize() {
    inputEl.style.height = "auto";
    inputEl.style.height = Math.min(inputEl.scrollHeight, 160) + "px";
  }

  function sendCurrentInput() {
    const text = inputEl.value.trim();
    if (!text || busy || !socket || socket.readyState !== WebSocket.OPEN) return;

    addUserMessage(text);
    socket.send(JSON.stringify({ type: "message", content: text }));

    inputEl.value = "";
    autoResize();
    setBusy(true);
    awaitingClarification = false;
    setHint(
      awaitingClarification ? "Answer the question above to continue." : "Working on it…",
      null
    );
  }

  composerEl.addEventListener("submit", (e) => {
    e.preventDefault();
    sendCurrentInput();
  });

  inputEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendCurrentInput();
    }
  });

  inputEl.addEventListener("input", () => {
    autoResize();
    sendBtn.disabled = busy || inputEl.value.trim().length === 0;
  });

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      inputEl.value = chip.getAttribute("data-query") || "";
      autoResize();
      sendBtn.disabled = busy || inputEl.value.trim().length === 0;
      sendCurrentInput();
    });
  });

  newBriefBtn.addEventListener("click", () => {
    // Fresh session: close and reopen the socket to get a new thread_id,
    // and reset the UI back to its initial state.
    if (socket) socket.close();
    threadEl.innerHTML = "";
    threadEl.appendChild(welcomeRestored());
    resetPipeline();
    topbarTitle.textContent = "New research";
    confidenceBadge.hidden = true;
    sessionCompany.textContent = "—";
    sessionConfidence.textContent = "—";
    sessionSources.textContent = "—";
    inputEl.placeholder = "Ask about a company — e.g. “Research Tesla”";
    awaitingClarification = false;
    currentStatusLine = null;
    setBusy(false);
    connect();
  });

  function welcomeRestored() {
    const clone = welcomeEl && welcomeEl.isConnected ? welcomeEl : buildWelcome();
    return clone;
  }

  function buildWelcome() {
    const div = document.createElement("div");
    div.className = "welcome";
    div.id = "welcome";
    div.innerHTML = `
      <h1 class="welcome__headline">Ask about any company.<br>Get a sourced research brief.</h1>
      <p class="welcome__sub">Four agents work in sequence — clarifying the request, searching the web, validating what they find, and writing up a structured brief with citations.</p>
      <div class="chips">
        <button class="chip" type="button" data-query="Give me a research brief on Tesla">Research Tesla</button>
        <button class="chip" type="button" data-query="Tell me about HDFC Bank">Tell me about HDFC Bank</button>
        <button class="chip" type="button" data-query="What does Anthropic do and who leads it?">Anthropic — overview &amp; leadership</button>
        <button class="chip" type="button" data-query="Research Shopify and its main competitors">Shopify vs. competitors</button>
      </div>`;
    div.querySelectorAll(".chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        inputEl.value = chip.getAttribute("data-query") || "";
        autoResize();
        sendBtn.disabled = busy || inputEl.value.trim().length === 0;
        sendCurrentInput();
      });
    });
    return div;
  }

  // ---------------------------------------------------------------------
  // Boot
  // ---------------------------------------------------------------------
  setBusy(false);
  sendBtn.disabled = true;
  connect();
})();