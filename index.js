"use strict";
/*
 * Odin for JavaScript / Node.
 *
 * Talk to a running Odin API (start it with: odin serve --require-key):
 *
 *   const { OdinClient } = require("odin-ai");
 *   const client = new OdinClient("http://127.0.0.1:8765", { apiKey: process.env.ODIN_API_KEY });
 *   console.log(await client.ask("What is physics?"));
 *
 * Or just ask, with defaults from ODIN_BASE_URL / ODIN_API_KEY:
 *
 *   const { ask } = require("odin-ai");
 *   console.log(await ask("What is physics?"));
 *
 * The CLI itself: npm install -g odin-ai, then run `odin`.
 * Answers come from the local model on the PC running Odin - keep your
 * API key on the server side, never ship it in browser code.
 */

class OdinClient {
  constructor(baseUrl, options = {}) {
    this.baseUrl = String(
      baseUrl || process.env.ODIN_BASE_URL || "http://127.0.0.1:8765"
    ).replace(/\/+$/, "");
    this.apiKey = options.apiKey || process.env.ODIN_API_KEY || "";
    const timeout = Number(options.timeoutMs);
    this.timeoutMs = Number.isFinite(timeout) && timeout > 0
      ? timeout : 120000;
    let parsed;
    try { parsed = new URL(this.baseUrl); } catch (_) {
      throw new Error(`Invalid Odin base URL: ${this.baseUrl}`);
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      throw new Error(`Odin base URL must be http(s): ${this.baseUrl}`);
    }
  }

  async _call(method, pathName, payload) {
    const headers = { "content-type": "application/json" };
    if (this.apiKey) headers.authorization = `Bearer ${this.apiKey}`;
    let response;
    try {
      response = await fetch(this.baseUrl + pathName, {
        method,
        headers,
        body: payload === undefined ? undefined : JSON.stringify(payload),
        signal: AbortSignal.timeout(this.timeoutMs),
      });
    } catch (err) {
      throw new Error(
        `Could not reach Odin at ${this.baseUrl} - is it running? ` +
        `Start it with: odin serve --require-key (${err.message})`
      );
    }
    const text = await response.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { raw: text }; }
    if (!response.ok) {
      throw new Error(`Odin API error ${response.status}: ${text.slice(0, 300)}`);
    }
    return data;
  }

  /** Ask your local AI one question. Returns the answer text.
   *  options.history: [{question, answer}, ...] earlier turns, so short
   *  follow-ups ("what is the conductance") keep the previous entity. */
  async ask(question, options = {}) {
    if (!String(question || "").trim()) {
      throw new Error("ask() needs a non-empty question");
    }
    const payload = { question: String(question) };
    if (Array.isArray(options.history) && options.history.length) {
      payload.history = options.history.slice(-8);
    }
    if (typeof options.web === "boolean") payload.web = options.web;
    // Answers are purified by default; opt in to citations explicitly.
    if (typeof options.showSources === "boolean") payload.show_sources = options.showSources;
    const data = await this._call("POST", "/ask", payload);
    return data.answer || "";
  }

  /** OpenAI-style chat. messages: [{role, content}, ...]. Returns reply text. */
  async chat(messages, model = "odin") {
    if (!Array.isArray(messages) || !messages.length) {
      throw new Error("chat() needs at least one message");
    }
    const data = await this._call("POST", "/v1/chat/completions", { model, messages });
    const content = data && data.choices && data.choices[0]
      && data.choices[0].message && data.choices[0].message.content;
    if (typeof content !== "string") {
      throw new Error("Odin API returned no chat reply");
    }
    return content;
  }

  async health() { return this._call("GET", "/health"); }
  async models() { return this._call("GET", "/v1/models"); }
}

async function ask(question, options = {}) {
  return new OdinClient(options.baseUrl, options).ask(question, options);
}

module.exports = { OdinClient, ask, version: "0.4.0" };
