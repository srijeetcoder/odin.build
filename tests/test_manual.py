import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from odin import cli, manualpdf, nextsteps

ROOT = pathlib.Path(__file__).resolve().parent.parent


def run_odin(home, args, inp, timeout=60, extra_env=None):
    env = dict(os.environ, ODIN_HOME=str(home),
               ODIN_NO_AUTO_SETUP="1", ODIN_NO_AUTO="1",
               ODIN_MANUAL_NO_OPEN="1")
    if extra_env:
        env.update(extra_env)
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
        self.assertEqual([str(i) for i in sorted(int(n) for n, _l, _c in cli.MENU_ITEMS)],
                         [str(i) for i in range(0, 17)])
        self.assertEqual(cli.MENU_ITEMS[0][1],
                         "Manual - start here (recommended)")

    def test_docs_manual_is_same_single_source(self):
        docs = (ROOT / "docs" / "MANUAL.md").read_text(encoding="utf-8")
        self.assertEqual(docs, nextsteps.MANUAL)

    def test_manual_is_detailed_decision_guide(self):
        for needle in ("Situation:", "Select:", "Done when:",
                       "Next step:", "10000", "Finished checklist",
                       "odin deploy update", "odin manual --pdf",
                       "start here (recommended)"):
            self.assertIn(needle, nextsteps.MANUAL)
        self.assertNotIn("shows at startup", nextsteps.MANUAL)
        self.assertNotIn("--show-at-start", nextsteps.MANUAL)


class TestManualPdf(unittest.TestCase):
    def test_pdf_generated_valid_and_text_present(self):
        out = pathlib.Path(tempfile.mkdtemp()) / "Odin-Manual.pdf"
        pages = manualpdf.render_manual_pdf(nextsteps.MANUAL, out)
        data = out.read_bytes()
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", data[-64:])
        self.assertGreaterEqual(pages, 3)
        self.assertIn(b"/Count " + str(pages).encode(), data)
        for needle in (b"ODIN", b"which number, when", b"Manual - start here",
                       b"Step 10", b"Finished checklist",
                       b"Page 1 of"):
            self.assertIn(needle, data)

    def test_pdf_path_override(self):
        with mock.patch.dict(os.environ,
                             {"ODIN_MANUAL_DIR": "/tmp/xyz-manual"}):
            self.assertEqual(manualpdf.manual_pdf_path(),
                             pathlib.Path("/tmp/xyz-manual/Odin-Manual.pdf"))

    def test_make_manual_pdf_opens_via_opener(self):
        out = pathlib.Path(tempfile.mkdtemp()) / "Odin-Manual.pdf"
        with mock.patch.object(cli, "open_file_default",
                               return_value=True) as opener, \
                mock.patch.dict(os.environ):
            os.environ.pop("ODIN_MANUAL_NO_OPEN", None)
            path, pages, opened = cli.make_manual_pdf(
                open_it=True, out_path=out)
        self.assertEqual(path, out)
        self.assertTrue(out.is_file())
        self.assertTrue(opened)
        opener.assert_called_once_with(out)

    def test_cmd_manual_pdf_no_open(self):
        home = guest_home()
        dl = pathlib.Path(tempfile.mkdtemp(prefix="odin-dl-"))
        r = run_odin(home, ["manual", "--pdf", "--no-open"], "",
                     extra_env={"ODIN_MANUAL_DIR": str(dl)})
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        pdf = dl / "Odin-Manual.pdf"
        self.assertTrue(pdf.is_file())
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
        self.assertIn("Manual saved:", r.stdout)
        self.assertIn(str(pdf), r.stdout)

    def test_cmd_manual_text_still_works(self):
        home = guest_home()
        r = run_odin(home, ["manual"], "")
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertIn("simple steps", r.stdout)


class TestMenuManual(unittest.TestCase):
    def test_startup_goes_straight_to_original_menu(self):
        home = guest_home()
        r = run_odin(home, [], "12\n")
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertIn("Type a number (0-16)", r.stdout)
        self.assertIn("Manual - start here (recommended)", r.stdout)
        self.assertNotIn("Press Enter for the menu", r.stdout)
        self.assertNotIn("Odin manual - when to select", r.stdout)

    def test_menu_zero_generates_pdf(self):
        home = guest_home()
        dl = pathlib.Path(tempfile.mkdtemp(prefix="odin-dl-"))
        r = run_odin(home, [], "0\n12\n",
                     extra_env={"ODIN_MANUAL_DIR": str(dl)})
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertTrue((dl / "Odin-Manual.pdf").is_file())
        self.assertIn("Manual saved:", r.stdout)


@unittest.skipUnless(os.name == "posix", "PTY test is POSIX-only")
class TestStartupPty(unittest.TestCase):
    def _pty_run(self, home, sends, extra_env=None):
        import pty
        import select
        import time
        env = dict(os.environ, ODIN_HOME=str(home),
                   ODIN_NO_AUTO_SETUP="1", ODIN_NO_AUTO="1",
                   ODIN_MANUAL_NO_OPEN="1", TERM="xterm")
        if extra_env:
            env.update(extra_env)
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

    def test_login_then_original_menu_directly_no_manual_gate(self):
        home = guest_home()
        out = self._pty_run(home, [("Type a number (0-16)", "12\n")])
        self.assertIn("Manual - start here (recommended)", out)
        self.assertNotIn("Press Enter for the menu", out)
        self.assertLess(out.index("Type a number (0-16)"), out.index("Bye."))

    def test_menu_zero_on_pty_generates_pdf(self):
        home = guest_home()
        dl = pathlib.Path(tempfile.mkdtemp(prefix="odin-dl-"))
        out = self._pty_run(
            home,
            [("Type a number (0-16)", "0\n"), ("Manual saved:", "12\n")],
            extra_env={"ODIN_MANUAL_DIR": str(dl)})
        self.assertTrue((dl / "Odin-Manual.pdf").is_file())
        self.assertIn("Odin-Manual.pdf", out)


if __name__ == "__main__":
    unittest.main()
