# Packaging Odin: npm + pip

Odin ships as **one codebase, two packages**, both named `odin-build`, both
versioned together (currently `0.3.0`). The brain is Python; the npm package
bundles that same Python code and launches it with the Python 3.9+ already on
the user's PC, so npm users need no pip step.

## Layout

| File | Purpose |
| --- | --- |
| `pyproject.toml` | pip/PyPI metadata, console scripts `odin` + `odin-force`, extras `[pdf]` / `[voice]` |
| `odin/__init__.py` | Python library API (`from odin import OdinAI, OdinClient`) |
| `odin/__main__.py` | `python -m odin` |
| `odin/cli.py` | The whole CLI + local AI core |
| `MANIFEST.in` | Files included in the pip sdist |
| `package.json` | npm metadata, `bin` entries, published `files` allowlist |
| `bin/odin.js` | npm launcher: finds Python 3.9+, runs bundled `python -m odin` |
| `bin/odin-force.js` | npm launcher for `odin-force` |
| `index.js` / `index.d.ts` | JavaScript client library (`require("odin-build")`) + TypeScript types |

## Install (users)

```bash
npm install -g odin-build      # then: odin        (needs Node 18+ and Python 3.9+)
npx odin-build                 # try once, no permanent install
pip install odin-build         # then: odin        (needs Python 3.9+)
pip install "odin-build[pdf,voice]"   # optional PDF + natural-voice extras
```

Until the registry releases are published, install from GitHub instead:

```bash
pip install git+https://github.com/srijeetcoder/odin.build.git
npm install -g github:srijeetcoder/odin.build
```

## JavaScript library use

```js
const { OdinClient, ask } = require("odin-build");
// Talk to a running Odin API (odin serve --require-key):
const client = new OdinClient("http://127.0.0.1:8765", { apiKey: process.env.ODIN_API_KEY });
console.log(await client.ask("What is physics?"));
console.log(await ask("What is gravity?")); // defaults from ODIN_BASE_URL / ODIN_API_KEY
```

Keep the API key server-side; never ship it in browser code.

## Licence

Odin is proprietary (see `LICENSE` and `NOTICE` in the repo root).
Package metadata therefore says `SEE LICENSE IN LICENSE` (npm) /
`Proprietary - see LICENSE` (pip), never MIT. Versions before 0.3.0
were MIT; that applies to those old versions only. This note is not
legal advice.

## Publish a release (maintainer)

1. Bump the version in **all four** places so they match:
   `pyproject.toml`, `package.json`, `odin/cli.py` (`VERSION`),
   `odin/__init__.py` (`__version__`), plus `index.js` (`version`).
2. Check the names are free / yours: `npm view odin-build` and the PyPI project
   page for `odin-build`. If a name is taken, rename in `package.json` /
   `pyproject.toml` only - the `odin` command stays the same.
3. pip: `python -m pip install build twine`, then
   `python -m build` and `python -m twine upload dist/*`
   (needs a PyPI account + API token).
4. npm: `npm login`, then `npm publish` (needs an npm account).
5. Smoke-test both from a clean machine/venv:
   `pip install odin-build && odin --version`,
   `npm install -g odin-build && odin --version`, `npx odin-build --version`.
