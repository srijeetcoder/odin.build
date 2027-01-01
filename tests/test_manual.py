import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from odin import cli, nextsteps

ROOT = pathlib.Path(__file__).resolve().parent.parent


def run_odin(home, args, inp, timeout=60):
    env = dict(os.environ, ODIN_HOME=str(home),
               ODIN_NO_AUTO_SETUP="1", ODIN_NO_AUTO="1")
    env.pop("ODIN_NO_MANUAL", None)
    return subprocess.run([sys.executable, "-m", "odin"] + args,
                          input=inp, capture_output=True, text=True,
                          timeout=timeout, cwd=ROOT, env=env)


def guest_home():
    home = pathlib.Path(tempfile.mkdtemp(prefix="odin-manual-"))
    (home / "account.json").write_text(
        json.dumps({"email": "guest@odin.local"}), encoding="utf-8")
    return home


class TestManualContent(unittest.TestCase):
    def test_manual_numbers_match_real_menu(self):
        for num, label, _color in cli.MENU_ITEMS:
            self.assertIn(f"{num}. {label}", nextsteps.MANUAL,
                          f"manual missing menu item {num}")
        self.assertEqual([n for n, _l, _c in cli.MENU_ITEMS],
                         [str(i) for i in range(1, 13)])

    def test_docs_manual_is_same_single_source(self):
        docs = (ROOT / "docs" / "MANUAL.md").read_text(encoding="utf-8")
        self.assertEqual(docs, nextsteps.MANUAL)

    def test_manual_is_detailed_decision_guide(self):
        for needle in ("Situation:", "Select:", "Done when:",
                       "Next step:", "10000", "Finished checklist",
                       "odin deploy update", "odin manual --show-at-start"):
            self.assertIn(needle, nextsteps.MANUAL)


class TestStartupManual(unittest.TestCase):
    def test_piped_run_never_waits_for_manual(self):
        home = guest_home()
        r = run_odin(home, [], "12\n", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertIn("Select 1-12", r.stdout)
        self.assertNotIn("Press Enter for the menu", r.stdout)

    def test_subcommand_never_shows_startup_manual(self):
        home = guest_home()
        r = run_odin(home, ["manual"], "", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertIn("when to select which option", r.stdout)
        self.assertNotIn("Press Enter for the menu", r.stdout)

    def test_hide_and_reenable_flags(self):
        home = guest_home()
        r = run_odin(home, ["manual", "--hide-at-start"], "")
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        cfg = json.loads((home / "config.json").read_text())
        self.assertTrue(cfg["hide_startup_manual"])
        r = run_odin(home, ["manual", "--show-at-start"], "")
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        cfg = json.loads((home / "config.json").read_text())
        self.assertFalse(cfg["hide_startup_manual"])


@unittest.skipUnless(os.name == "posix", "PTY test is POSIX-only")
class TestStartupManualPty(unittest.TestCase):
    def _pty_run(self, home, sends):
        """Run odin on a real PTY; sends = [(wait_for, text), ...]."""
        import pty
        import select
        import time
        env = dict(os.environ, ODIN_HOME=str(home),
                   ODIN_NO_AUTO_SETUP="1", ODIN_NO_AUTO="1",
                   TERM="xterm")
        env.pop("ODIN_NO_MANUAL", None)
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(ROOT)
            os.execve(sys.executable,
                      [sys.executable, "-m", "odin"], env)
        out = b""
        deadline = time.time() + 90
        try:
            for wait_for, text in sends:
                while wait_for.encode() not in out:
                    if time.time() > deadline:
                        self.fail(f"timeout waiting for {wait_for!r}; "
                                  f"got: {out[-2000:]!r}")
                    r, _w, _x = select.select([fd], [], [], 1)
                    if r:
                        try:
                            chunk = os.read(fd, 65536)
                        except OSError:
                            chunk = b""
                        if not chunk:
                            break
                        out += chunk
                os.write(fd, text.encode())
            # drain until exit
            while time.time() < deadline:
                r, _w, _x = select.select([fd], [], [], 1)
                if r:
                    try:
                        chunk = os.read(fd, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    out += chunk
                done, _status = os.waitpid(pid, os.WNOHANG)
                if done:
                    break
            else:
                self.fail(f"odin did not exit; got: {out[-2000:]!r}")
        finally:
            try:
                os.kill(pid, 9)
            except Exception:
                pass
            try:
                os.waitpid(pid, 0)
            except Exception:
                pass
        return out.decode("utf-8", "replace")

    def test_manual_after_login_then_enter_opens_menu(self):
        home = guest_home()
        out = self._pty_run(home, [
            ("Press Enter for the menu", "\n"),
            ("Select 1-12", "12\n"),
        ])
        self.assertIn("Odin manual - when to select which option", out)
        self.assertIn("Step 2 - AI is made, teach it more", out)
        self.assertLess(out.index("Press Enter for the menu"),
                        out.index("Select 1-12"))

    def test_h_hides_next_time_and_flag_brings_it_back(self):
        home = guest_home()
        out = self._pty_run(home, [
            ("Press Enter for the menu", "H\n"),
            ("Select 1-12", "12\n"),
        ])
        self.assertIn("Manual hidden at startup", out)
        cfg = json.loads((home / "config.json").read_text())
        self.assertTrue(cfg["hide_startup_manual"])
        # Next launch: no manual, straight to menu.
        out = self._pty_run(home, [("Select 1-12", "12\n")])
        self.assertNotIn("Press Enter for the menu", out)
        # Re-enable, next launch shows it again.
        r = run_odin(home, ["manual", "--show-at-start"], "")
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        out = self._pty_run(home, [
            ("Press Enter for the menu", "\n"),
            ("Select 1-12", "12\n"),
        ])
        self.assertIn("Press Enter for the menu", out)


if __name__ == "__main__":
    unittest.main()
