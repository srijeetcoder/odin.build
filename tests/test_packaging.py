"""Packaging guards: the npm tarball must contain every Python module
odin.cli imports, and every version stamp must agree."""
import fnmatch
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class NpmFilesTest(unittest.TestCase):
    def test_every_python_module_is_in_npm_files(self):
        files = json.loads(read("package.json"))["files"]
        modules = sorted(f for f in os.listdir(os.path.join(ROOT, "odin"))
                         if f.endswith(".py"))
        self.assertGreater(len(modules), 10)
        for mod in modules:
            rel = "odin/" + mod
            covered = any(
                rel == pat or rel.startswith(pat.rstrip("/") + "/")
                or fnmatch.fnmatch(rel, pat)
                for pat in files)
            self.assertTrue(covered,
                            "%s missing from package.json files: %s"
                            % (rel, files))

    def test_licence_and_notice_ship(self):
        files = json.loads(read("package.json"))["files"]
        self.assertIn("LICENSE", files)
        self.assertIn("NOTICE", files)


class VersionSyncTest(unittest.TestCase):
    def test_all_version_stamps_agree(self):
        npm = json.loads(read("package.json"))["version"]
        pyproject = re.search(r'^version = "([^"]+)"',
                              read("pyproject.toml"), re.M).group(1)
        init = re.search(r'__version__ = "([^"]+)"',
                         read("odin", "__init__.py")).group(1)
        js = re.search(r'version: "([^"]+)"', read("index.js")).group(1)
        self.assertEqual({npm, pyproject, init, js}, {npm})


if __name__ == "__main__":
    unittest.main()


class DocLinksTest(unittest.TestCase):
    def test_relative_doc_links_resolve(self):
        import re
        docs = ["README.md", "CHANGELOG.md", "SECURITY.md",
                "CONTRIBUTING.md", "docs/MANUAL.md",
                "docs/INTEGRATION.md", "docs/PACKAGING.md",
                "docs/TROUBLESHOOTING.md"]
        broken = []
        for doc in docs:
            text = read(*doc.split("/"))
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if link.startswith(("http://", "https://", "#",
                                    "mailto:")):
                    continue
                path = link.split("#")[0]
                if not path:
                    continue
                full = os.path.normpath(os.path.join(
                    ROOT, os.path.dirname(doc), path))
                if not os.path.exists(full):
                    broken.append("%s -> %s" % (doc, link))
        self.assertEqual(broken, [])
