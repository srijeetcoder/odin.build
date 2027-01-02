"""Ask your Odin AI from Python.

Two ways:
1. Library (offline, same PC):  from odin import OdinAI
2. HTTP client (any PC):        start `odin serve --require-key` on the
   Odin PC, then set ODIN_BASE_URL and ODIN_API_KEY and run this file.

The API key stays on the server side - never ship it in browser code.
"""
import os
import sys


def ask_via_http(question):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
    from odin import OdinClient
    client = OdinClient(
        os.environ.get("ODIN_BASE_URL", "http://127.0.0.1:8765"),
        api_key=os.environ.get("ODIN_API_KEY", ""))
    return client.ask(question)


def ask_via_library(question):
    from odin import OdinAI
    return OdinAI().ask(question)


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "What is photosynthesis?"
    mode = os.environ.get("ODIN_EXAMPLE_MODE", "http")
    answer = (ask_via_library(question) if mode == "library"
              else ask_via_http(question))
    print(answer)
