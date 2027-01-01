import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from odin import deploy_auto, deploy_update


class FakeCli:
    BUILD = "test-build"

    def __init__(self, home):
        self.HOME = Path(home)

    def ai_display_name(self, topic):
        return topic.upper()

    def export_ai(self, topic, out):
        folder = self.HOME / "topics" / topic
        data = (folder / "rag.json").read_bytes()
        Path(out).write_bytes(b"ODIN-EXPORT:" + data)
        return Path(out)

    def ui_info(self, *a):
        pass

    def ui_ok(self, *a):
        pass

    def ui_warn(self, *a):
        pass


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


class DeployUpdateTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.cli = FakeCli(self.home)
        topic_dir = self.home / "topics" / "thor"
        topic_dir.mkdir(parents=True)
        (topic_dir / "project.json").write_text(json.dumps(
            {"topic": "thor", "model": "Qwen3 4B"}))
        (topic_dir / "rag.json").write_text(json.dumps(
            {"chunks": [{"text": "old knowledge"}]}))
        # Simulated existing deploy repo: bare remote + working clone,
        # like srijeetcoder/thor.odin.build connected to Railway.
        self.remote = Path(tempfile.mkdtemp()) / "thor.odin.build.git"
        git(self.remote.parent, "init", "--bare", "-b", "main",
            str(self.remote))
        self.folder = Path(tempfile.mkdtemp()) / "odin-online-thor"
        git(self.folder.parent, "clone", str(self.remote), str(self.folder))
        (self.folder / "start.py").write_text("# old start\n")
        (self.folder / "ai.odin").write_bytes(b"old-export")
        git(self.folder, "config", "user.email", "t@t.t")
        git(self.folder, "config", "user.name", "T")
        git(self.folder, "add", "-A")
        git(self.folder, "commit", "-m", "initial deploy")
        git(self.folder, "push", "-u", "origin", "HEAD:main")
        deploy_update.save_state("thor", {
            "topic": "thor", "provider": "railway",
            "repo": "srijeetcoder/thor.odin.build",
            "url": "https://thor.example.app",
            "folder": str(self.folder), "auto_deploy": True,
            "deployed_version": "oldversion00",
            "deployed_hash": "0" * 64}, cli=self.cli)
        # AI learns something new locally (accepted sync).
        (topic_dir / "rag.json").write_text(json.dumps(
            {"chunks": [{"text": "old knowledge"},
                        {"text": "new self-learned knowledge"}]}))

    def healthy(self, version):
        def fetch(url):
            return 200, {"ok": True, "ready": True, "state": "ready",
                         "version": version, "hash": version + "f" * 52,
                         "expected_model": "Qwen3 4B"}
        return fetch

    def test_update_pushes_and_health_accepts(self):
        local = deploy_update.local_version("thor", cli=self.cli)
        result = deploy_update.update_deployment(
            self.cli, "thor", health_fn=self.healthy(local["version"]),
            sleep_fn=lambda s: None, minutes=1)
        self.assertTrue(result["updated"], result)
        self.assertTrue(result["pushed"])
        # Remote got the new export + version file, no secrets.
        show = git(self.remote, "show", "main:odin-version.json")
        doc = json.loads(show.stdout)
        self.assertEqual(doc["version"], local["version"])
        self.assertEqual(doc["model"], "Qwen3 4B")
        show_ai = git(self.remote, "show", "main:ai.odin")
        self.assertIn("new self-learned", show_ai.stdout)
        st = deploy_update.status("thor", cli=self.cli)
        self.assertTrue(st["up_to_date"])
        self.assertEqual(st["deployed_version"], local["version"])
        self.assertTrue(result["frontend"]["unchanged"])
        # Second update is a no-op.
        again = deploy_update.update_deployment(
            self.cli, "thor", health_fn=self.healthy(local["version"]),
            sleep_fn=lambda s: None, minutes=1)
        self.assertTrue(again["up_to_date"])

    def test_health_failure_rolls_back(self):
        calls = {"n": 0}

        def sick(url):
            calls["n"] += 1
            return 200, {"ok": True, "ready": False, "state": "retrying",
                         "version": "oldversion00",
                         "expected_model": "Qwen3 4B"}

        result = deploy_update.update_deployment(
            self.cli, "thor", health_fn=sick, sleep_fn=lambda s: None,
            minutes=0)
        self.assertFalse(result["updated"])
        self.assertTrue(result["rolled_back"], result)
        log = git(self.remote, "log", "--oneline", "main")
        self.assertIn("Revert", log.stdout)
        show = git(self.remote, "show", "main:ai.odin")
        self.assertEqual(show.stdout.strip(), "old-export")
        st = deploy_update.status("thor", cli=self.cli)
        self.assertEqual(st["deployed_version"], "oldversion00")
        self.assertEqual(st["last_update_result"], "rolled-back")

    def test_audit_failure_blocks_update(self):
        result = deploy_update.update_deployment(
            self.cli, "thor", audit_fn=lambda: {"passed": False})
        self.assertFalse(result["updated"])
        self.assertIn("audit", result["reason"])

    def test_auto_deploy_setting_and_status(self):
        self.assertTrue(deploy_update.auto_deploy_enabled("thor", cli=self.cli))
        deploy_update.set_auto_deploy("thor", False, cli=self.cli)
        skipped = deploy_update.maybe_auto_deploy(self.cli, "thor")
        self.assertTrue(skipped["skipped"])
        forced = deploy_update.maybe_auto_deploy(
            self.cli, "thor", force=True,
            health_fn=self.healthy(
                deploy_update.local_version("thor", cli=self.cli)["version"]),
            sleep_fn=lambda s: None, minutes=1)
        self.assertTrue(forced["updated"], forced)
        st = deploy_update.status("thor", cli=self.cli)
        self.assertFalse(st["auto_deploy"])
        self.assertTrue(st["up_to_date"])

    def test_chunked_parts_for_large_export(self):
        old_threshold, old_part = deploy_auto.LFS_THRESHOLD, deploy_auto.PART_SIZE
        deploy_auto.LFS_THRESHOLD, deploy_auto.PART_SIZE = 100, 64
        try:
            local = deploy_update.local_version("thor", cli=self.cli)
            # Make the export large enough to chunk.
            big = "x" * 500
            (self.home / "topics/thor/rag.json").write_text(
                json.dumps({"chunks": [{"text": big}]}))
            local = deploy_update.local_version("thor", cli=self.cli)
            result = deploy_update.update_deployment(
                self.cli, "thor", health_fn=self.healthy(local["version"]),
                sleep_fn=lambda s: None, minutes=1)
            self.assertTrue(result["updated"], result)
            self.assertGreaterEqual(result["parts"], 2)
            names = git(self.remote, "ls-tree", "--name-only", "main").stdout
            self.assertIn("ai.odin.part001", names)
            self.assertIn("ai.odin.parts.json", names)
        finally:
            deploy_auto.LFS_THRESHOLD, deploy_auto.PART_SIZE = \
                old_threshold, old_part

    def test_no_deployment_is_honest(self):
        result = deploy_update.update_deployment(self.cli, "unknown-ai")
        self.assertFalse(result["updated"])
        self.assertIn("deploy online", result["reason"])


if __name__ == "__main__":
    unittest.main()
