import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from odin import cloudlearn, selflearn


class CloudLearnTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.folder = Path(tempfile.mkdtemp()) / "cloud-repo"

    def test_workflow_yaml_cloud_trains_pc_merges(self):
        y = cloudlearn.workflow_yaml("thor")
        self.assertIn('cron: "0 * * * *"', y)
        self.assertIn("cancel-in-progress: false", y)
        self.assertIn("timeout-minutes: 25", y)
        self.assertIn("only at threshold", y)
        self.assertIn("workflow_dispatch", y)
        self.assertIn("contents: write", y)
        self.assertIn("upload-artifact", y)
        self.assertIn("KAGGLE_API_TOKEN", y)
        self.assertIn("never merges a GGUF", y)
        self.assertIn("git pull --rebase", y)
        self.assertNotIn("llama-quantize", y)

    def test_setup_writes_private_repo_files_and_state(self):
        selflearn.start("demo", home=self.home, approved_topics=["gravity"])
        result = cloudlearn.setup("demo", home=self.home,
                                  folder=self.folder, push=False)
        self.assertFalse(result["pushed"])
        self.assertTrue(result["steps"])
        wf = self.folder / ".github/workflows/odin-self-learn.yml"
        self.assertTrue(wf.is_file())
        self.assertTrue((self.folder / "state/self-learn-state.json").is_file())
        self.assertTrue((self.folder / "state/checkpoint.json").is_file())
        cfg = cloudlearn.load_config("demo", self.home)
        self.assertTrue(cfg["enabled"])
        self.assertIn("PC merges", cfg["architecture"])

    def test_secret_refused_in_state(self):
        with self.assertRaises(ValueError):
            cloudlearn.assert_no_secrets("token ghp_" + "a" * 30)

    def test_simulated_cloud_run_and_sync_merge(self):
        # Local AI learns one topic; cloud copy learns another; sync unions.
        selflearn.start("demo", home=self.home, threshold=1,
                        approved_topics=["photosynthesis"])
        cloudlearn.setup("demo", home=self.home, folder=self.folder,
                         push=False)
        # Simulate cloud runner: fresh ODIN_HOME restored from repo state.
        cloud_home = tempfile.mkdtemp()
        restored = cloudlearn.restore_state(
            "demo", self.folder / "state", home=cloud_home)
        self.assertTrue(restored["merged"])
        selflearn.start("demo", home=cloud_home, threshold=1,
                        approved_topics=["gravity"])
        summary = selflearn.run_once(
            "demo", home=cloud_home,
            search_fn=lambda q: [("Gravity", "https://en.wikipedia.org/wiki/Gravity", "")],
            scrape_fn=lambda url: {"title": "Gravity", "url": url, "blocks": [
                "Gravity is the attraction between masses that pulls objects "
                "toward each other across space and time.",
                "Gravity causes objects near Earth to fall toward the ground "
                "with increasing speed every second."]},
            sleep_fn=lambda s: None)
        self.assertTrue(summary["ran"])
        cloudlearn.export_state("demo", self.folder / "state", home=cloud_home)
        # Fake cloud adapter artifact arrives in repo folder.
        adapter = self.folder / "adapter"
        adapter.mkdir()
        (adapter / "adapter_config.json").write_text("{}")
        (adapter / "adapter_model.safetensors").write_bytes(b"x" * 64)
        result = cloudlearn.sync("demo", home=self.home,
                                 folder=self.folder, pull=False)
        self.assertTrue(result["adapter"]["installed"])
        self.assertTrue(cloudlearn.load_config("demo", self.home)["adapter_pending"])
        st = selflearn.status("demo", home=self.home)
        self.assertIn("gravity", [t.lower() for t in st["learned_topics"]])
        self.assertGreater(st["graph_nodes"], 0)

    def test_merge_states_conflict_safe_union(self):
        local = selflearn.load_state("demo", self.home)
        cloud = json.loads(json.dumps(local))
        cloud["learned_topics"].append(
            {"topic": "Gravity", "at": "2027-01-01", "sources": [],
             "chunks": 1, "examples": 1})
        merged = cloudlearn.merge_states(local, cloud)
        self.assertEqual(len(merged["learned_topics"]), 1)

    def test_stop_disables(self):
        cloudlearn.setup("demo", home=self.home, folder=self.folder,
                         push=False)
        result = cloudlearn.stop("demo", home=self.home)
        self.assertFalse(result["enabled"])
        self.assertFalse(cloudlearn.load_config("demo", self.home)["enabled"])

    def test_setup_existing_remote_divergent_merges_and_pushes(self):
        # Remote already exists with its own commit (cloud learned gravity,
        # old 6h workflow); local setup must fetch/merge/union, never force.
        def git(cwd, *args):
            subprocess.run(["git", "-c", "user.name=t",
                            "-c", "user.email=t@t", *args], cwd=cwd,
                           check=True, capture_output=True, text=True)
        bare = Path(tempfile.mkdtemp()) / "remote.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)],
                       check=True, capture_output=True)
        seed = Path(tempfile.mkdtemp()) / "seed"
        seed.mkdir()
        git(seed, "init", "-b", "main")
        (seed / ".github/workflows").mkdir(parents=True)
        (seed / ".github/workflows/odin-self-learn.yml").write_text(
            'cron: "0 */6 * * *"\n')
        (seed / "state").mkdir()
        cloud_state = selflearn.load_state("demo", tempfile.mkdtemp())
        cloud_state["learned_topics"].append(
            {"topic": "Gravity", "at": "2027-01-01", "sources": [],
             "chunks": 1, "examples": 1})
        (seed / "state/self-learn-state.json").write_text(
            json.dumps(cloud_state))
        (seed / "state/rag.json").write_text(json.dumps(
            {"chunks": [{"text": "cloud chunk", "source": "cloud"}]}))
        git(seed, "add", "-A"); git(seed, "commit", "-m", "cloud")
        git(seed, "remote", "add", "origin", str(bare))
        git(seed, "push", "origin", "HEAD:main")
        remote_head = subprocess.run(
            ["git", "-C", str(bare), "rev-parse", "main"],
            capture_output=True, text=True).stdout.strip()
        selflearn.start("demo", home=self.home, approved_topics=["gravity"])
        result = cloudlearn.setup("demo", home=self.home, folder=self.folder,
                                  repo=str(bare), push=True)
        self.assertTrue(result["pushed"], result["steps"])
        # Remote commit is an ancestor (merged, not force-pushed away).
        code = subprocess.run(
            ["git", "-C", str(bare), "merge-base", "--is-ancestor",
             remote_head, "main"]).returncode
        self.assertEqual(code, 0)
        wf = subprocess.run(
            ["git", "-C", str(bare), "show",
             "main:.github/workflows/odin-self-learn.yml"],
            capture_output=True, text=True).stdout
        self.assertIn('cron: "0 * * * *"', wf)
        state = json.loads(subprocess.run(
            ["git", "-C", str(bare), "show",
             "main:state/self-learn-state.json"],
            capture_output=True, text=True).stdout)
        self.assertIn("Gravity",
                      [t["topic"] for t in state["learned_topics"]])
        rag = json.loads(subprocess.run(
            ["git", "-C", str(bare), "show", "main:state/rag.json"],
            capture_output=True, text=True).stdout)
        self.assertIn("cloud chunk", [c["text"] for c in rag["chunks"]])

    def test_kaggle_train_requires_secret(self):
        result = cloudlearn.kaggle_train("demo", home=self.home)
        self.assertFalse(result["ran"])


if __name__ == "__main__":
    unittest.main()


class SecretScanProvidersTest(unittest.TestCase):
    def test_connector_key_shapes_are_refused_in_cloud_state(self):
        from odin.cloudlearn import assert_no_secrets
        for fake in ("xai-" + "a" * 20, "nvapi-" + "b" * 20,
                     "tvly-" + "c" * 20, "gsk_" + "d" * 20):
            with self.assertRaises(ValueError):
                assert_no_secrets("state " + fake)
        self.assertTrue(assert_no_secrets("clean state, no keys"))
