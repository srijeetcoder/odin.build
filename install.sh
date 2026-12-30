#!/bin/sh
echo "Installing Odin..."
python3 -m pip install --upgrade git+https://github.com/srijeetcoder/odin.build.git
echo "Done. Type: odin"
odin
