(() => {
  // Storage keys keep authentication, transport, and pending-message state across page reloads.
  const TOKEN_KEY = "messagingToken";
  const USER_KEY = "messagingUser";
  const PROTOCOL_KEY = "messagingProtocol";
  const PENDING_KEY = "messagingPending";
  const ENCRYPTION_PASSPHRASE_KEY = "messagingEncryptionPassphrase";

  // Cache DOM nodes once so UI updates do not repeatedly query the document.
  const elements = {
    authPanel: document.querySelector("#auth-panel"),
    authForm: document.querySelector("#auth-form"),
    username: document.querySelector("#username"),
    password: document.querySelector("#password"),
    protocol: document.querySelector("#protocol"),
    loginButton: document.querySelector("#login-button"),
    registerButton: document.querySelector("#register-button"),
    authNotice: document.querySelector("#auth-notice"),
    chatLayout: document.querySelector("#chat-layout"),
    connectionStatus: document.querySelector("#connection-status"),
    signedInAs: document.querySelector("#signed-in-as"),
    contactsList: document.querySelector("#contacts-list"),
    refreshUsers: document.querySelector("#refresh-users"),
    logoutButton: document.querySelector("#logout-button"),
    emptyState: document.querySelector("#empty-state"),
    activeChat: document.querySelector("#active-chat"),
    conversationName: document.querySelector("#conversation-name"),
    encryptionStatus: document.querySelector("#encryption-status"),
    offlineBanner: document.querySelector("#offline-banner"),
    messages: document.querySelector("#messages"),
    composer: document.querySelector("#composer"),
    encryptToggle: document.querySelector("#encrypt-toggle"),
    encryptionPassphrase: document.querySelector("#encryption-passphrase"),
    messageInput: document.querySelector("#message-input"),
    sendButton: document.querySelector("#send-button"),
    connectUrl: document.querySelector("#connect-url")
  };

  // Shared in-memory application state for authentication, connections, contacts, and messages.
  const state = {
    token: localStorage.getItem(TOKEN_KEY),
    username: localStorage.getItem(USER_KEY),
    socket: null,
    peer: null,
    users: [],
    contacts: [],
    messages: new Map(),
    pending: new Map(),
    cursors: {},
    reconnectTimer: null,
    reconnectAttempt: 0,
    protocol: localStorage.getItem(PROTOCOL_KEY) || "ws",
    eventSource: null
  };

  try {
    // Pending messages are restored so an interrupted send can be retried after reload.
    state.pending = new Map(Object.entries(JSON.parse(localStorage.getItem(PENDING_KEY) || "{}")));
  } catch {
    state.pending = new Map();
  }
  elements.encryptionPassphrase.value = sessionStorage.getItem(ENCRYPTION_PASSPHRASE_KEY) || "";
  elements.protocol.value = state.protocol;

  // Show an authentication or form notice, with optional error styling.
  function showNotice(message, isError = false) {
    elements.authNotice.textContent = message;
    elements.authNotice.className = `notice${isError ? " notice-error" : ""}`;
    elements.authNotice.hidden = false;
  }

  // Load the server's LAN address and show/clickable-link that exact URL for phone access.
  async function loadLocalAddress() {
    try {
      const data = await fetch("/api/local-address").then((response) => {
        if (!response.ok) throw new Error("Could not detect the local address.");
        return response.json();
      });
      elements.connectUrl.textContent = data.url;
      elements.connectUrl.href = data.url;
      elements.connectUrl.hidden = false;
      const qrImage = document.querySelector(".qr-container img");
      if (qrImage) qrImage.src = `/connect_qr.png?v=${encodeURIComponent(data.url)}`;
    } catch (error) {
      elements.connectUrl.textContent = `${location.protocol}//${location.hostname}:8000/`;
      elements.connectUrl.href = elements.connectUrl.textContent;
      elements.connectUrl.hidden = false;
    }
  }

  // Hide the authentication notice.
  function clearNotice() {
    elements.authNotice.hidden = true;
  }

  // Update the connection label and its visual state.
  function setConnectionStatus(status, kind = "") {
    elements.connectionStatus.textContent = status;
    elements.connectionStatus.className = `status${kind ? ` status-${kind}` : ""}`;
  }

  // Perform a JSON API request and attach the bearer token when the user is signed in.
  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const response = await fetch(path, { ...options, headers });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
  }

  // Submit a login or registration request, then enter the chat UI on success.
  async function authenticate(mode) {
    clearNotice();
    const username = elements.username.value.trim();
    const password = elements.password.value;
    if (!username || !password) return;

    elements.loginButton.disabled = true;
    elements.registerButton.disabled = true;
    try {
      const data = await api(`/api/${mode}`, {
        method: "POST",
        body: JSON.stringify({ username, password })
      });
      state.token = data.token;
      state.username = data.username;
      localStorage.setItem(TOKEN_KEY, state.token);
      localStorage.setItem(USER_KEY, state.username);
      enterChat();
    } catch (error) {
      showNotice(error.message, true);
    } finally {
      elements.loginButton.disabled = false;
      elements.registerButton.disabled = false;
    }
  }

  // Create the stable direct-message conversation ID shared by the two sorted usernames.
  function conversationId(peer) {
    return `dm:${[state.username, peer].sort().join(":")}`;
  }

  // Switch from authentication to chat and start loading data and network connections.
  function enterChat() {
    elements.authPanel.hidden = true;
    elements.chatLayout.hidden = false;
    elements.signedInAs.textContent = `Signed in as ${state.username}`;
    loadUsers();
    loadConversations();
    connect();
  }

  // Clear local authentication state and close active network connections.
  function logout() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    state.token = null;
    state.username = null;
    state.peer = null;
    if (state.socket) state.socket.close();
    if (state.eventSource) state.eventSource.close();
    state.socket = null;
    state.eventSource = null;
    elements.chatLayout.hidden = true;
    elements.authPanel.hidden = false;
    elements.username.value = "";
    elements.password.value = "";
  }

  // Fetch the registered-user list and rebuild the contacts UI.
  async function loadUsers() {
    try {
      state.users = await api("/api/users");
      renderContacts();
    } catch (error) {
      showGlobalError(error.message);
    }
  }

  // Fetch existing conversations, update sequence cursors, and rebuild contacts.
  async function loadConversations() {
    try {
      const conversations = await api("/api/conversations");
      state.contacts = conversations.map((item) => item.peer);
      for (const item of conversations) state.cursors[item.conv] = item.last_seq || 0;
      renderContacts();
    } catch (error) {
      showGlobalError(error.message);
    }
  }

  // Route an API or connection error to the banner or the authentication notice.
  function showGlobalError(message) {
    if (elements.authPanel.hidden) {
      elements.offlineBanner.textContent = message;
      elements.offlineBanner.hidden = false;
    } else {
      showNotice(message, true);
    }
  }

  // Merge users and prior conversation peers, exclude the current user, and render sorted contact buttons.
  function renderContacts() {
    const names = new Set([...state.users, ...state.contacts]);
    names.delete(state.username);
    const sorted = [...names].sort((a, b) => a.localeCompare(b));
    elements.contactsList.replaceChildren();

    if (!sorted.length) {
      const item = document.createElement("li");
      item.textContent = "No contacts yet";
      item.className = "signed-in-as";
      elements.contactsList.append(item);
      return;
    }

    for (const name of sorted) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "contact-button";
      if (name === state.peer) button.classList.add("is-selected");
      button.textContent = name;
      button.addEventListener("click", () => selectPeer(name));
      item.append(button);
      elements.contactsList.append(item);
    }
  }

  // Select a contact and load and display that direct-message conversation history.
  async function selectPeer(peer) {
    state.peer = peer;
    elements.emptyState.hidden = true;
    elements.activeChat.hidden = false;
    elements.conversationName.textContent = peer;
    elements.messages.replaceChildren();
    renderContacts();

    try {
      const conv = conversationId(peer);
      const data = await api(`/api/history?conv=${encodeURIComponent(conv)}&limit=1000`);
      state.messages.set(conv, data.messages || []);
      for (const message of data.messages || []) {
        state.cursors[conv] = Math.max(state.cursors[conv] || 0, message.seq);
      }
      renderMessages();
    } catch (error) {
      showGlobalError(error.message);
    }
  }

  // Rebuild the selected conversation, decrypting encrypted entries before display.
  async function renderMessages() {
    if (!state.peer) return;
    const conv = conversationId(state.peer);
    const messages = state.messages.get(conv) || [];
    elements.messages.replaceChildren();

    for (const message of messages) {
      let body = message.body;
      if (message.enc) {
        body = await ChatCrypto.decrypt(
          body,
          elements.encryptionPassphrase.value,
          [state.username, state.peer]
        );
      }
      appendMessage(message, body);
    }
    elements.messages.scrollTop = elements.messages.scrollHeight;
  }

  // Create and append one incoming or outgoing message bubble with status and metadata.
  function appendMessage(message, body) {
    const outgoing = message.sender === state.username;
    const item = document.createElement("li");
    item.className = `message ${outgoing ? "message-outgoing" : "message-incoming"}`;

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";
    const text = document.createElement("p");
    text.className = "message-body";
    text.textContent = body;

    const meta = document.createElement("div");
    meta.className = "message-meta";
    if (outgoing) {
      const delivery = document.createElement("span");
      delivery.className = "delivery-status";
      const pending = state.pending.has(message.id);
      delivery.textContent = pending ? "Pending" : "Delivered";
      delivery.classList.add(pending ? "is-pending" : "is-delivered");
      meta.append(delivery);
    }
    if (message.enc) {
      const lock = document.createElement("span");
      lock.className = "lock-indicator";
      lock.textContent = "Locked";
      meta.append(lock);
    }
    const time = document.createElement("time");
    time.textContent = new Date(message.ts * 1000).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit"
    });
    meta.append(time);

    bubble.append(text, meta);
    item.append(bubble);
    elements.messages.append(item);
  }

  // Start the selected WebSocket or HTTP/SSE transport and configure its reconnect lifecycle.
  function connect() {
    if (!state.token) return;
    if (state.reconnectTimer) clearTimeout(state.reconnectTimer);
    setConnectionStatus("Connecting", "connecting");
    elements.offlineBanner.hidden = true;

    if (state.protocol === "http") {
      connectHttp();
      return;
    }

    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${protocol}//${location.host}/ws`);
    state.socket = socket;

    socket.addEventListener("open", () => {
      state.reconnectAttempt = 0;
      setConnectionStatus("Online", "online");
      socket.send(JSON.stringify({
        type: "hello",
        token: state.token,
        last_seen: state.cursors
      }));
      flushPending();
    });

    socket.addEventListener("message", (event) => {
      let message;
      try {
        message = JSON.parse(event.data);
      } catch {
        return;
      }
      handleSocketMessage(message);
    });

    socket.addEventListener("close", () => {
      if (state.socket !== socket) return;
      setConnectionStatus("Reconnecting", "reconnecting");
      elements.offlineBanner.hidden = false;
      scheduleReconnect();
    });

    socket.addEventListener("error", () => {
      socket.close();
    });
  }

  // Schedule a bounded exponential-backoff reconnection attempt.
  function scheduleReconnect() {
    if (!state.token || state.reconnectTimer) return;
    const delay = Math.min(1000 * (2 ** state.reconnectAttempt), 15000);
    state.reconnectAttempt += 1;
    state.reconnectTimer = setTimeout(() => {
      state.reconnectTimer = null;
      connect();
    }, delay);
  }

  // Poll conversation history for HTTP transport and feed newly sequenced records into the UI pipeline.
  async function syncHttpHistory() {
    try {
      const conversations = await api("/api/conversations");
      for (const conversation of conversations) {
        const after = state.cursors[conversation.conv] || 0;
        const data = await api(
          `/api/history?conv=${encodeURIComponent(conversation.conv)}&after=${after}&limit=1000`
        );
        if (data.messages?.length) {
          handleSocketMessage({
            type: "sync",
            conv: conversation.conv,
            messages: data.messages
          });
        }
      }
    } catch (error) {
      showGlobalError(error.message);
    }
  }

  // Open an SSE event stream for HTTP mode and synchronize history when it becomes available.
  function connectHttp() {
    if (state.eventSource) state.eventSource.close();
    const eventSource = new EventSource(
      `/events?user=${encodeURIComponent(state.username)}`
    );
    state.eventSource = eventSource;

    eventSource.onopen = () => {
      state.reconnectAttempt = 0;
      setConnectionStatus("Online", "online");
      elements.offlineBanner.hidden = true;
      syncHttpHistory();
      flushPending();
    };

    eventSource.onmessage = (event) => {
      try {
        handleSocketMessage(JSON.parse(event.data));
      } catch {
        return;
      }
    };

    eventSource.onerror = () => {
      setConnectionStatus("Reconnecting", "reconnecting");
      elements.offlineBanner.hidden = false;
      eventSource.close();
      scheduleReconnect();
    };
  }

  // Route server acknowledgements, message records, synchronized history, and errors to the application state.
  function handleSocketMessage(message) {
    
    if (message.type === "welcome") {
      elements.offlineBanner.hidden = true;
      return;
    }

    if (message.type === "ack") {
      const pending = state.pending.get(message.id);
      if (pending) pending.ack = message;
      if (pending && pending.conv === conversationId(state.peer)) {
        const local = state.messages.get(pending.conv) || [];
        const record = {
          conv: pending.conv,
          seq: message.seq,
          id: message.id,
          sender: state.username,
          body: pending.storedBody,
          enc: pending.encrypted,
          ts: message.ts
        };
        if (!local.some((item) => item.id === record.id)) local.push(record);
        state.messages.set(pending.conv, local);
        renderMessages();
        state.pending.delete(message.id);
        savePending();
      }
      state.cursors[message.conv] = message.seq;
      return;
    }

    if (message.type === "msg") {
      const conv = message.conv;
      const local = state.messages.get(conv) || [];
      if (!local.some((item) => item.id === message.id)) local.push(message);
      state.messages.set(conv, local);
      state.cursors[conv] = Math.max(state.cursors[conv] || 0, message.seq);
      if (state.peer && conv === conversationId(state.peer)) renderMessages();
      if (!state.contacts.includes(message.sender)) state.contacts.push(message.sender);
      renderContacts();
      return;
    }

    if (message.type === "sync") {
      const conv = message.conv;
      const local = state.messages.get(conv) || [];
      for (const record of message.messages || []) {
        if (!local.some((item) => item.id === record.id)) local.push(record);
        state.cursors[conv] = Math.max(state.cursors[conv] || 0, record.seq);
      }
      state.messages.set(conv, local);
      if (state.peer && conv === conversationId(state.peer)) renderMessages();
      return;
    }

    if (message.type === "error") {
      elements.offlineBanner.textContent = message.detail || message.code || "The server rejected the request.";
      elements.offlineBanner.hidden = false;
    }
  }

  // Validate and encrypt the composed text, queue it for delivery, and attempt transmission.
  async function sendMessage(event) {
    event.preventDefault();
    if (!state.peer) return;

    const plainBody = elements.messageInput.value.trim();
    if (!plainBody) return;
    const encrypted = elements.encryptToggle.checked;
    let body = plainBody;
    if (encrypted) {
      const passphrase = elements.encryptionPassphrase.value;
      if (passphrase.length < 8) {
        elements.offlineBanner.textContent = "Enter a shared encryption passphrase of at least 8 characters.";
        elements.offlineBanner.hidden = false;
        elements.encryptionPassphrase.focus();
        return;
      }
      sessionStorage.setItem(ENCRYPTION_PASSPHRASE_KEY, passphrase);
      try {
        body = await ChatCrypto.encrypt(plainBody, passphrase, [state.username, state.peer]);
      } catch (error) {
        elements.offlineBanner.textContent = error.message;
        elements.offlineBanner.hidden = false;
        return;
      }
    }

    const id = crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
    const conv = conversationId(state.peer);
    const peer = state.peer;
    state.pending.set(id, { conv, to: peer, storedBody: body, encrypted });
    savePending();
    await transmitPending(id);
    elements.messageInput.value = "";
  }

  // Persist queued outgoing messages so delivery can resume after a reload.
  function savePending() {
    localStorage.setItem(PENDING_KEY, JSON.stringify(Object.fromEntries(state.pending)));
  }

  // Build and transmit one pending message over the active WebSocket or HTTP connection.
  async function transmitPending(id) {
    const pending = state.pending.get(id);
    if (!pending) return;

    const envelope = {
      type: "msg",
      id,
      to: pending.to,
      body: pending.storedBody,
      enc: pending.encrypted
    };

    if (state.protocol === "http") {
      if (!state.eventSource || state.eventSource.readyState !== EventSource.OPEN) return;
      try {
        const response = await fetch(
          `/send?user=${encodeURIComponent(state.username)}`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(envelope)
          }
        );
        const message = await response.json();
        if (response.ok && message.type === "ack") handleSocketMessage(message);
      } catch {
        elements.offlineBanner.hidden = false;
      }
      return;
    }

    if (!state.socket || state.socket.readyState !== WebSocket.OPEN) {
      elements.offlineBanner.hidden = false;
      return;
    }
    
    state.socket.send(JSON.stringify(envelope));
  }

  // Retry every locally queued message after a transport reconnect.
  function flushPending() {
    for (const id of [...state.pending.keys()]) transmitPending(id);
  }

  // Submit the login form and prevent the browser from performing a full-page reload.
  elements.authForm.addEventListener("submit", (event) => {
    event.preventDefault();
    authenticate("login");
  });
  // Start registration when the Create account button is pressed.
  elements.registerButton.addEventListener("click", () => authenticate("register"));
  // Refresh both registered users and existing conversations.
  elements.refreshUsers.addEventListener("click", () => {
    loadUsers();
    loadConversations();
  });
  // Clear the active session when Sign out is pressed.
  elements.logoutButton.addEventListener("click", logout);
  // Persist the selected transport and reconnect using that protocol.
  elements.protocol.addEventListener("change", () => {
    state.protocol = elements.protocol.value;
    localStorage.setItem(PROTOCOL_KEY, state.protocol);
    if (state.socket) state.socket.close();
    if (state.eventSource) state.eventSource.close();
    state.socket = null;
    state.eventSource = null;
    connect();
  });
  // Send the composer contents when the form is submitted.
  elements.composer.addEventListener("submit", sendMessage);
  // Persist passphrase changes and immediately re-render encrypted message bodies.
  elements.encryptionPassphrase.addEventListener("input", () => {
    sessionStorage.setItem(ENCRYPTION_PASSPHRASE_KEY, elements.encryptionPassphrase.value);
    if (state.peer) renderMessages();
  });
  // Update encryption status styling and clear stale connection warnings.
  elements.encryptToggle.addEventListener("change", () => {
    elements.encryptionStatus.textContent = elements.encryptToggle.checked
      ? (globalThis.isSecureContext ? "Encrypted" : "Encrypted over HTTP")
      : "Unencrypted";
    elements.encryptionStatus.classList.toggle("is-encrypted", elements.encryptToggle.checked);
    elements.offlineBanner.hidden = true;
  });
  // Submit with Enter while allowing Shift+Enter to insert a new line.
  elements.messageInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      elements.composer.requestSubmit();
    }
  });

  if (elements.encryptToggle.checked) {
    elements.encryptionStatus.textContent = globalThis.isSecureContext
      ? "Encrypted"
      : "Encrypted over HTTP";
    elements.encryptionStatus.classList.add("is-encrypted");
  }

  if (!ChatCrypto.isAvailable()) {
    elements.encryptToggle.checked = false;
    elements.encryptToggle.disabled = true;
    elements.encryptionPassphrase.disabled = true;
    elements.encryptionStatus.textContent = "Encryption unavailable";
  }

  // Resolve and display the LAN URL as soon as the front-end initializes.
  loadLocalAddress();

  if (state.token && state.username) enterChat();
})();
