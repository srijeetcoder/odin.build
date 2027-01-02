# Odin from JavaScript / Node

```bash
# On the Odin PC:
odin serve --require-key

# Then, anywhere with Node 18+:
export ODIN_BASE_URL=http://127.0.0.1:8765
export ODIN_API_KEY=<your Odin API key from: odin api-key create>
node ask.js "What is photosynthesis?"
```

In your own project: `npm install odin-build`, then
`const { OdinClient } = require("odin-build");`
