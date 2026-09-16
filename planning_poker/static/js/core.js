/* Shared kernel: API client, OTP session handling, tiny DOM helpers. */
"use strict";

const $ = (id) => document.getElementById(id);

const DOM = {
  text(tag, value, className) {
    const el = document.createElement(tag);
    if (value !== undefined && value !== null) el.textContent = String(value);
    if (className) el.className = className;
    return el;
  },
  bold(value) { return DOM.text("b", value); },
  code(value) { return DOM.text("code", value); },
  pill(value, extra) { return DOM.text("span", value, "pill" + (extra ? " " + extra : "")); },
  option(value, label, selected) {
    const el = document.createElement("option");
    el.value = value; el.textContent = label;
    if (selected) el.selected = true;
    return el;
  },
  frag(nodes) {
    const f = document.createDocumentFragment();
    nodes.forEach((n) => f.append(typeof n === "string" ? document.createTextNode(n) : n));
    return f;
  },
  flash(id, message, ms = 2200) {
    const el = $(id); if (!el) return;
    el.textContent = message;
    setTimeout(() => { if (el.textContent === message) el.textContent = ""; }, ms);
  },
};

class ApiError extends Error {
  constructor(status, code, message) { super(message); this.status = status; this.code = code; }
}

const Session = {
  KEY: "pp_session_token",                  // per TAB: sessionStorage
  get token() { return sessionStorage.getItem(Session.KEY); },
  set token(value) {
    if (value) sessionStorage.setItem(Session.KEY, value);
    else sessionStorage.removeItem(Session.KEY);
  },
  identity: null,
};

const Api = {
  async call(path, { method = "GET", body } = {}) {
    const headers = { "Content-Type": "application/json" };
    if (Session.token) headers["Authorization"] = "Bearer " + Session.token;
    const response = await fetch(path, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
    });
    let payload = {};
    try { payload = await response.json(); } catch (_) { /* empty body */ }
    if (!response.ok) {
      throw new ApiError(response.status, payload.code || "error",
        payload.error || "HTTP " + response.status);
    }
    return payload;
  },
  get(path) { return Api.call(path); },
  post(path, body) { return Api.call(path, { method: "POST", body: body || {} }); },
};

/* ------------------------------ OTP sign-in ------------------------------ */
const Auth = {
  _resolve: null,

  async currentIdentity() {
    if (!Session.token) return null;
    try {
      const data = await Api.get("/api/auth/me");
      Session.identity = data.identity;
      return data.identity;
    } catch (error) {
      if (error.status === 401) { Session.token = null; return null; }
      throw error;
    }
  },

  /** Resolves with the identity; shows the OTP dialog when needed. */
  async require({ context = "" } = {}) {
    const existing = await Auth.currentIdentity();
    if (existing) return existing;
    return Auth.promptSignIn({ context });
  },

  promptSignIn({ context = "" } = {}) {
    const dialog = $("authDialog");
    dialog.hidden = false;
    $("authEmail").focus();
    Auth._context = context;
    return new Promise((resolve) => { Auth._resolve = resolve; });
  },

  async signOut() {
    await Api.post("/api/auth/logout", {});
    Session.token = null; Session.identity = null;
  },
};

(function wireAuthDialog() {
  const error = (message) => { $("authError").textContent = message || ""; };

  async function sendCode() {
    error("");
    try {
      const data = await Api.post("/api/auth/request-code", {
        email: $("authEmail").value, context: Auth._context || "",
      });
      $("authStep2").hidden = false;
      $("authCode").focus();
      if (data.dev_code) {                     // local/dev: auto-fill the code
        $("authCode").value = data.dev_code;
        $("authHint").textContent = data.dev_hint || "Development mode: code auto-filled.";
      } else {
        $("authHint").textContent = "We sent a 6-digit code to " + data.email + ".";
      }
    } catch (err) { error(err.message); }
  }

  async function verify() {
    error("");
    try {
      const data = await Api.post("/api/auth/verify", {
        email: $("authEmail").value, code: $("authCode").value,
      });
      Session.token = data.session_token;
      Session.identity = data.identity;
      $("authDialog").hidden = true;
      $("authStep2").hidden = true;
      $("authCode").value = "";
      if (Auth._resolve) { Auth._resolve(data.identity); Auth._resolve = null; }
    } catch (err) { error(err.message); }
  }

  $("authSend").addEventListener("click", sendCode);
  $("authResend").addEventListener("click", sendCode);
  $("authVerify").addEventListener("click", verify);
  $("authEmail").addEventListener("keydown", (e) => { if (e.key === "Enter") sendCode(); });
  $("authCode").addEventListener("keydown", (e) => { if (e.key === "Enter") verify(); });
})();
