"""Simulated auto-run tests: scheduler, update, sync, lock, backoff."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from odin import autorun as ar


class FakeResult:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def enable_ai(home, topic="offline-exam-doubt-solver"):
    folder = Path(home) / "self-learn"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{topic}-cloud.json").write_text(json.dumps(
        {"topic": topic, "enabled": True, "repo": "x/y"}), encoding="utf-8")


class AutoRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_windows_scheduler_one_xml_task_hourly_and_logon(self):
        # Real-PC bug: HOURLY task created, ONLOGON task Access denied.
        calls = []
        ok, detail, partial = ar.install_scheduler(
            home=self.home, system="Windows",
            runner=lambda c: calls.append(c) or FakeResult(0))
        self.assertTrue(ok)
        self.assertFalse(partial)
        joined = [" ".join(c) for c in calls]
        creates = [j for j in joined if "/Create" in j]
        self.assertEqual(len(creates), 1)  # ONE task, not two
        self.assertIn("/XML", creates[0])
        self.assertNotIn("ONLOGON", " ".join(joined))
        self.assertTrue(any("/Query" in j for j in joined))  # verified
        xml = (self.home / "auto-task.xml").read_text(encoding="utf-16")
        self.assertIn("<LogonTrigger>", xml)
        self.assertIn("<Interval>PT1H</Interval>", xml)
        self.assertIn("LeastPrivilege", xml)
        self.assertIn("InteractiveToken", xml)
        self.assertIn("run-now", xml)

    def test_windows_xml_denied_falls_back_hourly_partial(self):
        def runner(c):
            j = " ".join(c)
            if "/XML" in j and "/Create" in j:
                return FakeResult(1, stdout="ERROR: Access is denied.")
            return FakeResult(0, stdout="SUCCESS")
        ok, detail, partial = ar.install_scheduler(
            home=self.home, system="Windows", runner=runner)
        self.assertTrue(ok)       # hourly live => auto ON, not failure
        self.assertTrue(partial)
        self.assertIn("Access is denied", detail)  # exact reason
        result = ar.turn_on(home=self.home, system="Windows", runner=runner)
        self.assertTrue(result["enabled"] and result["partial"])
        self.assertTrue(ar.load_config(self.home)["scheduler_partial"])

    def test_windows_total_failure_exact_error(self):
        ok, detail, partial = ar.install_scheduler(
            home=self.home, system="Windows",
            runner=lambda c: FakeResult(1, stdout="ERROR: Access is denied."))
        self.assertFalse(ok)
        self.assertIn("Access is denied", detail)
        self.assertNotIn("unknown error", detail)

    def test_turn_on_off_status(self):
        enable_ai(self.home)
        result = ar.turn_on(home=self.home, system="Windows",
                            runner=lambda c: FakeResult(0),
                            current_build="auto-run-1")
        self.assertTrue(result["enabled"])
        self.assertEqual(result["ais"], ["offline-exam-doubt-solver"])
        st = ar.status(home=self.home, system="Windows",
                       runner=lambda c: FakeResult(0))
        self.assertTrue(st["enabled"] and st["scheduler_installed"])
        off = ar.turn_off(home=self.home, system="Windows",
                          runner=lambda c: FakeResult(0))
        self.assertFalse(off["enabled"])
        self.assertFalse(ar.load_config(self.home)["enabled"])

    def test_self_update_new_build_stops_run(self):
        enable_ai(self.home)
        ar.turn_on(home=self.home, system="Windows",
                   runner=lambda c: FakeResult(0))
        synced = []
        result = ar.run_once(
            home=self.home, current_build="old-1",
            sync_fn=lambda t: synced.append(t),
            update_fn=lambda: {"checked": True, "updated": True,
                               "build": "new-2", "note": "updated"},
            notify_fn=lambda t, m: None)
        self.assertTrue(result["updated"])
        self.assertEqual(synced, [])  # new code serves next run
        self.assertEqual(ar.load_config(self.home)["build"], "new-2")

    def test_self_update_fetch_and_pip(self):
        calls = []
        result = ar.self_update(
            "old-1", home=self.home,
            fetch=lambda url: 'BUILD = "new-2"\n',
            runner=lambda c: calls.append(c) or FakeResult(0))
        self.assertTrue(result["updated"])
        self.assertIn("pip", " ".join(calls[0]))
        same = ar.self_update("new-2", home=self.home,
                              fetch=lambda url: 'BUILD = "new-2"\n',
                              runner=lambda c: FakeResult(0))
        self.assertFalse(same["updated"])
        offline = ar.self_update("new-2", home=self.home,
                                 fetch=lambda url: (_ for _ in ()).throw(
                                     OSError("offline")))
        self.assertFalse(offline["checked"])

    def test_run_syncs_all_enabled_with_retry(self):
        enable_ai(self.home, "thor-topic")
        enable_ai(self.home, "second-ai")
        ar.turn_on(home=self.home, system="Windows",
                   runner=lambda c: FakeResult(0))
        attempts = {"thor-topic": 0}
        synced = []

        def flaky(topic):
            if topic == "thor-topic":
                attempts[topic] += 1
                if attempts[topic] < 3:
                    raise RuntimeError("network blip")
            synced.append(topic)

        result = ar.run_once(
            home=self.home, current_build="auto-run-1", sync_fn=flaky,
            update_fn=lambda: {"checked": True, "updated": False,
                               "note": "up to date"},
            notify_fn=lambda t, m: None, sleep_fn=lambda s: None)
        self.assertEqual(sorted(result["synced"]),
                         ["second-ai", "thor-topic"])
        self.assertEqual(result["failed"], [])
        self.assertTrue(ar.read_logs(self.home))

    def test_failure_sets_backoff_and_skips(self):
        enable_ai(self.home)
        ar.turn_on(home=self.home, system="Windows",
                   runner=lambda c: FakeResult(0))

        def boom(topic):
            raise RuntimeError("deploy health failed")

        result = ar.run_once(
            home=self.home, current_build="auto-run-1", sync_fn=boom,
            update_fn=lambda: {"checked": True, "updated": False,
                               "note": "ok"},
            notify_fn=lambda t, m: None, sleep_fn=lambda s: None)
        self.assertEqual(len(result["failed"]), 1)
        cfg = ar.load_config(self.home)
        self.assertEqual(cfg["failures"], 1)
        self.assertTrue(cfg["backoff_until"])
        skipped = ar.run_once(home=self.home, sync_fn=lambda t: None,
                              notify_fn=lambda t, m: None)
        self.assertFalse(skipped["ran"])  # backing off
        forced = ar.run_once(  # manual run-now bypasses backoff
            home=self.home, sync_fn=lambda t: None, force=True,
            update_fn=lambda: {"checked": True, "updated": False,
                               "note": "ok"},
            notify_fn=lambda t, m: None)
        self.assertTrue(forced["ran"])

    def test_lock_no_overlap_and_stale_steal(self):
        lock = ar.AutoLock(self.home)
        self.assertTrue(lock.acquire())
        other = ar.AutoLock(self.home)
        self.assertFalse(other.acquire())
        lock.release()
        self.assertTrue(other.acquire())
        other.release()
        # stale lock from a crashed run is stolen
        stale = ar.AutoLock(self.home)
        stale.path.parent.mkdir(parents=True, exist_ok=True)
        stale.path.write_text("{}", encoding="utf-8")
        import os, time
        old = time.time() - ar.LOCK_STALE_SECONDS - 60
        os.utime(stale.path, (old, old))
        self.assertTrue(stale.acquire())
        stale.release()

    def test_scheduler_output_captured_never_leaks(self):
        # Real-PC cosmetic bug: schtasks SUCCESS/ERROR/XML/table leaked
        # into `odin auto on/status`. _run must capture child output.
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            result = ar._run([sys.executable, "-c",
                              "print('SUCCESS: leaked');"
                              "import sys; print('ERROR: leaked',"
                              " file=sys.stderr)"])
        self.assertEqual(buf.getvalue(), "")
        self.assertIn("SUCCESS", result.stdout)
        self.assertIn("ERROR", result.stderr)

    def test_off_by_default(self):
        result = ar.run_once(home=self.home, sync_fn=lambda t: None,
                             notify_fn=lambda t, m: None)
        self.assertFalse(result["ran"])


if __name__ == "__main__":
    unittest.main()


class ReadLogsEdgeCasesTest(unittest.TestCase):
    def test_junk_line_count_falls_back_instead_of_empty(self):
        import tempfile
        from pathlib import Path
        from odin.autorun import log, read_logs
        with tempfile.TemporaryDirectory() as home:
            log(Path(home), "first")
            log(Path(home), "second")
            self.assertEqual(len(read_logs(Path(home), lines="junk")), 2)
            self.assertEqual(len(read_logs(Path(home), lines=1)), 1)
