# Odin

Build your own local AI from the terminal. Works on a weak laptop: 4 GB RAM, i3, no GPU. No API key required.

## Quick start

```bash
# Windows PowerShell, one line:
irm https://raw.githubusercontent.com/srijeetcoder/odin.build/main/install.ps1 | iex

# Mac/Linux:
curl -s https://raw.githubusercontent.com/srijeetcoder/odin.build/main/install.sh | sh
```

`odin run` detects your system (RAM, CPU, GPU), recommends a base model, lets you pick with 1-2-3-4 keys, downloads it, and asks your topic.

## Commands

```bash
odin                              # menu: 1 Train, 2 Connect frontend/backend, 3 Test, 4 Exit
odin system                       # system info + recommended model
odin rag add notes.pdf            # add documents to your topic
odin rag search "photosynthesis"  # search your documents
odin ask "what is photosynthesis" # ask your local AI
odin train-data                   # generate LoRA training data from documents
odin train-data --teacher         # better data using GEMINI_API_KEY / GROQ_API_KEY if set
odin serve                        # local API on http://127.0.0.1:8765
```

## Models

| Key | Model | Size | RAM needed |
|---|---|---|---|
| 1 | Qwen3 0.6B | ~640 MB | 2 GB |
| 2 | Llama 3.2 1B Instruct | ~800 MB | 4 GB |
| 3 | Qwen3 1.7B | ~1.8 GB | 6 GB |
| 4 | Qwen3 4B | ~2.5 GB | 8 GB |

Generated answers need llama.cpp (`llama-cli` on PATH). Without it, Odin still answers extractively from your documents with sources.

## Hackathon workflow (12 hours, weak laptop)

1. Home: `odin run`, pick model, download, test. Generate LoRA data, fine-tune on Kaggle/GPU if wanted, merge, convert to GGUF, carry on USB.
2. Venue hour 0-1: setup kit, test one question.
3. Hour 1-4: `odin rag add` topic documents, check answers.
4. Hour 4-8: build frontend/backend, connect with `odin serve` API: `POST /ask {"question": "..."}`.
5. Hour 8-10: evaluate on 20 held-out questions, note score.
6. Hour 10-12: demo + backup video.

## Frontend integration

```js
const res = await fetch("http://127.0.0.1:8765/ask", {
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify({ question: "your question" })
});
const { answer } = await res.json();
```

## Honest limits

- Topic knowledge comes from RAG documents, not magic training. LoRA teaches style/behaviour.
- First token on a weak i3: roughly 0.5-2 s with RAG context. Full answer takes seconds.
- Optional teacher APIs (Gemini/Groq) only improve training-data generation. The final AI runs offline.

## Online deployment (phone / any computer)

Local network: `odin serve --host 0.0.0.0` then open `http://<laptop-ip>:8765` from phone on same Wi-Fi.
Public link for demo: run `cloudflared tunnel --url http://127.0.0.1:8765` or `ngrok http 8765`, share the HTTPS link, frontend fetches `<link>/ask`.
Deploy permanently: this repo has a Dockerfile. Deploy on Render/Railway/Hugging Face Spaces (Docker), set port 8765, frontend fetches the deployed URL + `/ask`. Note: free cloud tiers may not hold the model file; RAG-only mode still answers from documents.

## LoRA fine-tuning on Kaggle

1. `odin fine-tune` generates `~/.odin/topics/<topic>/train.jsonl`.
2. Upload train.jsonl as a private Kaggle dataset.
3. Kaggle notebook, GPU T4, install trl peft bitsandbytes accelerate.
4. QLoRA train base model (same family as your Odin model) 1-3 epochs on train.jsonl.
5. Merge adapter, convert to GGUF with llama.cpp `convert_hf_to_gguf.py`, quantize Q4_K_M.
6. Download GGUF, replace model file in `~/.odin/models/`, test with menu option 3.
