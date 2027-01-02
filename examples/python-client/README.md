# Odin from Python

```bash
# On the Odin PC:
odin serve --require-key

# Then, anywhere:
export ODIN_BASE_URL=http://127.0.0.1:8765
export ODIN_API_KEY=<your Odin API key from: odin api-key create>
python ask.py "What is photosynthesis?"
```

Offline library mode on the same PC (no server):

```bash
ODIN_EXAMPLE_MODE=library python ask.py "What is photosynthesis?"
```
