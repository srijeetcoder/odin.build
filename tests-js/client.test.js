"use strict";
const assert = require("node:assert");
const { OdinClient } = require("../index.js");

async function main() {
  assert.throws(() => new OdinClient("not a url"), /Invalid Odin base URL/);
  assert.throws(() => new OdinClient("ftp://example.com"), /http/);
  assert.strictEqual(new OdinClient("http://127.0.0.1:8765///").baseUrl,
                     "http://127.0.0.1:8765");
  assert.strictEqual(new OdinClient(undefined, { timeoutMs: -5 }).timeoutMs,
                     120000);
  const client = new OdinClient("http://127.0.0.1:8765");
  await assert.rejects(() => client.ask("   "), /non-empty question/);
  await assert.rejects(() => client.chat([]), /at least one message/);
  console.log("client.test.js OK");
}
main().catch((err) => { console.error(err); process.exit(1); });
