#!/bin/sh
echo "Installing Odin..."
python3 -m pip install --upgrade git+https://github.com/srijeetcoder/odin.build.git
echo "Installing Odin's useful libraries (llama.cpp ~40 MB, PDF/Word, web scraping,"
echo "natural voices, live dictation ~250 MB, share tunnel) - one-time download."
echo "If anything fails, Odin still opens and 'odin setup' retries."
python3 -m odin.cli setup --all --yes || true
echo "Done. Type: odin"
odin
