"use strict";
/* Ask your Odin AI from Node.js.
 *
 * On the Odin PC:  odin serve --require-key
 * Then:            ODIN_API_KEY=<key> node ask.js "What is photosynthesis?"
 *
 * Keep the API key on the server side - never ship it in browser code.
 */
const { OdinClient } = require("../../index.js");

async function main() {
  const question = process.argv.slice(2).join(" ")
    || "What is photosynthesis?";
  const client = new OdinClient(
    process.env.ODIN_BASE_URL || "http://127.0.0.1:8765",
    { apiKey: process.env.ODIN_API_KEY || "" });
  console.log(await client.ask(question));
}

main().catch((err) => { console.error(err.message); process.exit(1); });
