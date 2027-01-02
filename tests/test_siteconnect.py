"""Website connect spec tests with a mock server (no real network).

Covers ODIN_CLI_CONNECT_SPEC.md part 9: pairing good/bad/used code,
token storage, heartbeat + requests, job validation/refusals,
approved job stages, needs_user pause, pause request at safe point,
sync payload secret scan, disconnect, 401, offline.
"""
import json
import os
import pathlib
import tempfile
import unittest

from odin import siteconnect as sc


class MockServer:
    """In-memory website. Records every payload for secret scanning."""

    def __init__(self):
        self.codes = {"K7QM4XRD": True}
        self.jobs = []
        self.requests = []
        self.received = []          # (method, path, payload)
        self.results = []
        self.statuses = []
        self.syncs = []
        self.heartbeats = []
        self.seen_events = set()
        self.sync_enabled = True
        self.offline = False
        self.revoke = False

    def __call__(self, method, url, headers, body):
        if self.offline:
            raise ConnectionError("no internet")
        path = "/" + url.split("/", 3)[3] if url.count("/") >= 3 else url
        payload = json.loads(body.decode()) if body else None
        self.received.append((method, path, payload, dict(headers)))
        if path == "/api/device/pair":
            code = payload["code"]
            if not self.codes.get(code):
                return 400, {"error": {"code": "code_not_valid"}}, {}
            self.codes[code] = False          # one-time use
            return 201, {"device_id": "dev_1",
                         "device_token": "odt_testtoken123456",
                         "heartbeat_seconds": 45}, {}
        if self.revoke or headers.get("Authorization") != \
                "Bearer odt_testtoken123456":
            return 401, {"error": {"code": "unauthorized"}}, {}
        if path == "/api/device/heartbeat":
            self.heartbeats.append(payload)
            return 200, {"heartbeat_seconds": 45,
                         "sync_enabled": self.sync_enabled,
                         "job_waiting": bool(self.jobs),
                         "sync_wanted": False,
                         "requests": list(self.requests)}, {}
        if path == "/api/device/status":
            if payload["event_id"] not in self.seen_events:
                self.seen_events.add(payload["event_id"])
                self.statuses.append(payload)
            return 204, {}, {}
        if path == "/api/device/sync":
            self.syncs.append(payload)
            return 204, {}, {}
        if path == "/api/device/jobs/next":
            if not self.jobs:
                return 204, {}, {}
            return 200, {"job": self.jobs.pop(0)}, {}
        if path.startswith("/api/device/jobs/") and \
                path.endswith("/result"):
            self.results.append((path, payload))
            return 204, {}, {}
        return 404, {"error": {"code": "not_found"}}, {}


def make_client(home, server):
    return sc.SiteClient(pathlib.Path(home), version="0.3.0",
                         site_url="http://localhost:3000",
                         transport=server, sleep=lambda s: None,
                         rng=lambda: 0)


class TestPairing(unittest.TestCase):
    def test_good_bad_used_code_and_token_storage(self):
        with tempfile.TemporaryDirectory() as td:
            server = MockServer()
            client = make_client(td, server)
            with self.assertRaises(sc.SiteError):
                client.pair("WRONG-CODE", "Study PC")
            # spaces, dash and case are ignored
            client.pair(" k7qm-4xrd ", "Study PC")
            self.assertTrue(client.connected())
            self.assertIn("Connected as 'Study PC'",
                          client.status_text())
            # used code does not work again
            client2 = make_client(td + "-b", server)
            with self.assertRaises(sc.SiteError):
                client2.pair("K7QM4XRD", "Other PC")
            # token never in the normal settings/state file
            state = (pathlib.Path(td) / "site_connect.json").read_text()
            self.assertNotIn("odt_testtoken", state)
            # pairing payload carried no user name / path / key
            sent = json.dumps(server.received)
            self.assertNotIn("odt_testtoken123456",
                             json.dumps([r[2] for r in server.received
                                         if r[1].endswith("/pair")]))

    def test_site_url_rules(self):
        self.assertEqual(sc.validate_site_url("https://odin.example/"),
                         "https://odin.example")
        self.assertEqual(
            sc.validate_site_url("http://localhost:3000"),
            "http://localhost:3000")
        with self.assertRaises(ValueError):
            sc.validate_site_url("http://evil.example")
        with self.assertRaises(ValueError):
            sc.validate_site_url("")


class TestJobs(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self.td.name)
        self.server = MockServer()
        self.client = make_client(self.home, self.server)
        self.client.pair("K7QM4XRD", "Study PC")
        # one existing AI for ai_ref tests
        folder = self.home / "topics" / "tutor-ai"
        folder.mkdir(parents=True)
        (folder / "project.json").write_text(json.dumps(
            {"name": "Tutor AI", "model": "Qwen3 1.7B"}))
        self.ai_ref = sc.ai_ref_for(self.home, "tutor-ai")
        self.assertNotIn("tutor", self.ai_ref)

    def tearDown(self):
        self.td.cleanup()

    def runner(self, handlers=None, ask=None, interactive=True):
        return sc.JobRunner(
            self.client,
            handlers or {"make_ai": self.fake_make,
                         "train_ai": self.fake_make,
                         "sync_status": self.fake_make},
            ask_user=ask or (lambda q: "yes"),
            interactive=interactive, sleep=lambda s: None,
            poll_seconds=0)

    def fake_make(self, params, report, control):
        for stage in (2, 3, 4, 5, 6, 7):
            report(stage)
            control.check()
        return {"ai_ref": self.ai_ref, "model_name": "Qwen3 1.7B",
                "fine_tuned": False}

    def test_unknown_extra_and_path_params_refused(self):
        cases = [
            ({"id": "j1", "type": "run_shell",
              "params": {"cmd": "rm -rf /"}}, "unknown_type"),
            ({"id": "j2", "type": "make_ai",
              "params": {"name": "X", "topic": "y", "extra": "z"}},
             "bad_params"),
            ({"id": "j3", "type": "make_ai",
              "params": {"name": "X",
                         "topic": "C:\\Users\\me\\secret.txt"}},
             "bad_params"),
            ({"id": "j4", "type": "make_ai",
              "params": {"name": "X",
                         "topic": "see https://evil.example/x"}},
             "bad_params"),
            ({"id": "j5", "type": "train_ai",
              "params": {"ai_ref": "nope", "focus_note": ""}},
             "ai_not_found"),
        ]
        for job, reason in cases:
            self.server.jobs = [job]
            outcome = self.runner().run_once()
            self.assertEqual(outcome, f"refused:{reason}", job)
            self.assertEqual(self.server.results[-1][1]["state"],
                             "refused")
            self.assertEqual(self.server.results[-1][1]["reason_code"],
                             reason)

    def test_approved_job_runs_stages_and_result_once(self):
        self.server.jobs = [{"id": "job_1", "type": "make_ai",
                             "params": {"name": "Tutor AI",
                                        "topic": "class 10 maths",
                                        "purpose": ""}}]
        outcome = self.runner().run_once()
        self.assertEqual(outcome, "completed")
        stages = [s["job"]["stage"] for s in self.server.statuses]
        self.assertEqual(stages, [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(len(self.server.results), 1)
        result = self.server.results[0][1]
        self.assertEqual(result["state"], "completed")
        self.assertFalse(result["summary"]["fine_tuned"])
        # heartbeat lists only running/paused; job is gone after done
        self.runner().heartbeat_once()
        self.assertEqual(self.server.heartbeats[-1]["jobs"], [])

    def test_user_said_no_and_always_saved(self):
        job = {"id": "job_2", "type": "make_ai",
               "params": {"name": "X", "topic": "y", "purpose": ""}}
        self.server.jobs = [dict(job)]
        self.assertEqual(self.runner(ask=lambda q: "no").run_once(),
                         "refused:user_said_no")
        self.server.jobs = [dict(job)]
        self.assertEqual(self.runner(ask=lambda q: "always").run_once(),
                         "completed")
        # always is saved: next job asks nobody, and can switch off
        self.server.jobs = [dict(job)]
        self.assertEqual(
            self.runner(ask=lambda q: "no").run_once(), "completed")
        self.runner().set_always(False)
        self.server.jobs = [dict(job)]
        self.assertEqual(self.runner(ask=lambda q: "no").run_once(),
                         "refused:user_said_no")

    def test_needs_user_pause_when_nobody_there(self):
        self.server.jobs = [{"id": "job_3", "type": "make_ai",
                             "params": {"name": "X", "topic": "y",
                                        "purpose": ""}}]
        outcome = self.runner(interactive=False).run_once()
        self.assertEqual(outcome, "paused:needs_user")
        self.assertEqual(self.server.statuses[-1]["job"]["state"],
                         "paused")
        self.assertEqual(self.server.statuses[-1]["job"]["reason_code"],
                         "needs_user")
        self.assertEqual(self.server.results, [])  # pause is no result

    def test_pause_request_at_safe_point_then_resume(self):
        runner = self.runner()
        seen = []

        def handler(params, report, control):
            report(2)
            # website asks to pause; heartbeat delivers the request
            self.server.requests = [{"job_id": "job_4",
                                     "action": "pause"}]
            runner.heartbeat_once()
            self.server.requests = [{"job_id": "job_4",
                                     "action": "resume"}]
            # resume arrives while paused at the safe point
            orig_sleep = runner._sleep
            runner._sleep = lambda s: runner.heartbeat_once()
            try:
                control.check()
            finally:
                runner._sleep = orig_sleep
            seen.append("resumed")
            for stage in (3, 4, 5, 6, 7):
                report(stage)
            return {"ai_ref": self.ai_ref, "model_name": "Qwen3 1.7B",
                    "fine_tuned": False}

        runner.handlers["make_ai"] = handler
        self.server.jobs = [{"id": "job_4", "type": "make_ai",
                             "params": {"name": "X", "topic": "y",
                                        "purpose": ""}}]
        self.assertEqual(runner.run_once(), "completed")
        self.assertEqual(seen, ["resumed"])
        states = [(s["job"]["state"], s["job"]["reason_code"])
                  for s in self.server.statuses]
        self.assertIn(("paused", "user_paused"), states)

    def test_teacher_pause_is_honest_no_result(self):
        def handler(params, report, control):
            report(2)
            raise sc.SitePause("teacher_quota_ended")
        runner = self.runner()
        runner.handlers["make_ai"] = handler
        self.server.jobs = [{"id": "job_5", "type": "make_ai",
                             "params": {"name": "X", "topic": "y",
                                        "purpose": ""}}]
        self.assertEqual(runner.run_once(),
                         "paused:teacher_quota_ended")
        self.assertEqual(self.server.results, [])

    def test_sync_payload_has_no_secrets_or_paths(self):
        # poison the project file: sync must still not leak it
        folder = self.home / "topics" / "tutor-ai"
        (folder / "project.json").write_text(json.dumps({
            "name": "Tutor AI", "model": "Qwen3 1.7B",
            "teacher_key": "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKE12",
            "path": "C:\\Users\\someone\\.odin\\topics\\tutor-ai"}))
        payload = sc.build_sync(self.home)
        text = json.dumps(payload)
        self.assertNotIn("AIza", text)
        self.assertNotIn("C:\\\\Users", text)
        self.assertNotIn("tutor-ai", text)   # ai_ref is random
        self.assertEqual(sc.scan_payload(payload, home=self.home), "")
        self.client.send_sync(payload)
        # every payload the mock ever received passes the scan
        for _m, _p, body, _h in self.server.received:
            if body:
                self.assertEqual(
                    sc.scan_payload(body, home=self.home), "")

    def test_scan_blocks_secret_payload_locally(self):
        with self.assertRaises(sc.SiteError):
            self.client.send_sync({"ais": [{"name":
                                            "gsk_12345678901234567890"}]})

    def test_disconnect_and_401_stop_sending(self):
        self.client.disconnect()
        self.assertFalse(self.client.connected())
        self.assertIn("Not connected", self.client.status_text())
        # reconnect, then website revokes: next call deletes token
        self.server.codes["ABCD1234"] = True
        self.client.pair("ABCD1234", "Study PC")
        self.server.revoke = True
        told = []
        self.client.on_disconnected = lambda: told.append(True)
        with self.assertRaises(sc.SiteError):
            self.client.heartbeat([])
        self.assertFalse(self.client.connected())
        self.assertEqual(told, [True])

    def test_offline_local_work_continues(self):
        self.server.offline = True
        runner = self.runner()
        self.assertTrue(runner.run_once().startswith("offline"))
        with self.assertRaises(sc.SiteError):
            self.client.heartbeat([])

    def test_sync_enabled_false_sends_empty_jobs(self):
        self.server.sync_enabled = False
        runner = self.runner()
        runner.jobs.upsert({"job_id": "j", "cli_job_ref": "local-1",
                            "ai_ref": self.ai_ref, "type": "make_ai",
                            "state": "running", "stage": 2,
                            "percent": None, "eta_seconds": None,
                            "reason_code": None})
        runner.heartbeat_once()   # learns sync_enabled=false
        runner.heartbeat_once()   # now sends empty jobs
        self.assertEqual(self.server.heartbeats[-1]["jobs"], [])
        self.assertFalse(self.client.send_sync({"ais": [],
                                                "usage": []}))


if __name__ == "__main__":
    unittest.main()
