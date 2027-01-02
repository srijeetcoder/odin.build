# Odin examples

- [`python-client/`](python-client/) - ask your AI from Python,
  offline library or HTTP client.
- [`js-client/`](js-client/) - ask your AI from Node.js with
  `OdinClient`.
- [`thor-chat/`](thor-chat/) - a deployable chat page for a finished
  Odin AI (THOR), with the API key kept server-side.

Start the API first with `odin serve --require-key`, create a key with
`odin api-key create`, and keep that key on the server side - never in
browser code.
