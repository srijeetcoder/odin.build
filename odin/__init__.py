"""Odin - make your own local AI, and use it anywhere.

Library use (no server, fully offline):

    from odin import OdinAI
    ai = OdinAI()                      # your current AI, or OdinAI("pyq-gen-ai")
    print(ai.ask("What is physics?"))
    ai.add_documents(["notes.pdf"])
    ai.connect_database("app.db")
    print(ai.query_database("SELECT name FROM students LIMIT 5"))

Talk to a running/deployed Odin API:

    from odin import OdinClient
    client = OdinClient("https://my-odin.example.com", api_key="odin_sk_...")
    print(client.ask("What is physics?"))
"""
__all__ = ["OdinAI", "OdinClient", "ask_ai", "create_api_key", "connect_database"]
__version__ = "0.3.0"


def __getattr__(name):
    # Lazy: importing odin.cli here would warn under `python -m odin.cli`.
    if name in __all__:
        from . import cli
        return getattr(cli, name)
    raise AttributeError(f"module 'odin' has no attribute {name!r}")
