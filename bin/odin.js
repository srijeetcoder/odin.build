#!/usr/bin/env node
"use strict";
/*
 * Odin npm launcher.
 * The Odin brain is Python (bundled in this package under odin/), so this
 * thin Node wrapper finds a Python 3.9+ on the machine and runs
 * `python -m odin ...` with the bundled code on PYTHONPATH.
 * No pip install needed. Set ODIN_PYTHON to force a specific interpreter.
 */
const { spawn, spawnSync } = require("child_process");
const path = require("path");

const PACKAGE_ROOT = path.join(__dirname, "..");
const FORCE = process.argv[1] && path.basename(process.argv[1]).includes("odin-force");

function pythonCandidates() {
  const list = [];
  if (process.env.ODIN_PYTHON) list.push([process.env.ODIN_PYTHON, []]);
  if (process.platform === "win32") {
    list.push(["py", ["-3"]], ["python", []], ["python3", []]);
  } else {
    list.push(["python3", []], ["python", []]);
  }
  return list;
}

function probe(cmd, preArgs) {
  try {
    const r = spawnSync(cmd, [...preArgs, "-c",
      "import sys; print('%d.%d' % sys.version_info[:2])"],
      { encoding: "utf8", timeout: 15000, windowsHide: true });
    if (r.status !== 0 || !r.stdout) return null;
    const [major, minor] = r.stdout.trim().split(".").map(Number);
    return major > 3 || (major === 3 && minor >= 9) ? `${major}.${minor}` : null;
  } catch (_) {
    return null;
  }
}

function findPython() {
  for (const [cmd, preArgs] of pythonCandidates()) {
    if (probe(cmd, preArgs)) return { cmd, preArgs };
  }
  return null;
}

function main() {
  const args = process.argv.slice(2);
  const found = findPython();
  if (!found) {
    console.error("");
    console.error("  Odin needs Python 3.9 or newer, and none was found on this PC.");
    console.error("  Install Python (free, 1 minute): https://www.python.org/downloads/");
    console.error("  On Windows, tick 'Add python.exe to PATH' during setup,");
    console.error("  then run:  odin");
    console.error("  Already have Python somewhere? Set ODIN_PYTHON to its full path.");
    console.error("");
    process.exit(1);
  }
  const moduleArgs = FORCE
    ? ["-c", "from odin.cli import force_main; force_main()", ...args]
    : ["-m", "odin", ...args];
  const env = Object.assign({}, process.env, {
    PYTHONPATH: process.env.PYTHONPATH
      ? PACKAGE_ROOT + path.delimiter + process.env.PYTHONPATH
      : PACKAGE_ROOT,
    PYTHONIOENCODING: process.env.PYTHONIOENCODING || "utf-8",
    ODIN_INSTALLED_VIA: "npm",
  });
  const child = spawn(found.cmd, [...found.preArgs, ...moduleArgs],
    { stdio: "inherit", env, windowsHide: false });
  for (const sig of ["SIGINT", "SIGTERM"]) {
    process.on(sig, () => { try { child.kill(sig); } catch (_) {} });
  }
  child.on("error", (err) => {
    console.error(`  Could not start Python (${found.cmd}): ${err.message}`);
    process.exit(1);
  });
  child.on("exit", (code, signal) => {
    if (signal) process.kill(process.pid, signal);
    else process.exit(code === null ? 1 : code);
  });
}

main();
