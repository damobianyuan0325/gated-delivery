import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/gated-delivery/scripts/review_changes.py"


@unittest.skipUnless(shutil.which("git"), "review scope requires Git")
class ReviewScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve()
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.com")
        (self.repo / "report.py").write_text("original\n", encoding="utf-8")
        self.commit("baseline")
        self.baseline = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(
            ("git", "-C", str(self.repo), *args), env=self.env, text=True
        ).strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)

    def cli(self, mode, *flags):
        return subprocess.run(
            (sys.executable, "-B", str(SCRIPT), "--repo", str(self.repo), "--mode", mode, *flags),
            capture_output=True, text=True, env=self.env,
        )

    def result(self, mode, *flags):
        run = self.cli(mode, *flags)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_release_pins_both_snapshots_even_after_branch_moves(self):
        self.git("tag", "v1")
        (self.repo / "report.py").rename(self.repo / "chart.py")
        self.commit("ship chart")
        shipped = self.git("rev-parse", "HEAD")
        self.git("tag", "-a", "v2", "-m", "second release")
        (self.repo / "later.py").touch()
        self.commit("after release")
        (self.repo / "chart.py").unlink()
        expected = {"mode": "release", "base": self.baseline, "head": shipped,
                    "files": ["chart.py", "report.py"], "state": "ready"}
        for before, after in (("v1", "refs/tags/v2"), (self.baseline, shipped)):
            self.assertEqual(self.result("release", "--base", before, "--head", after), expected)
        same = self.result("release", "--base", "v2", "--head", shipped)
        self.assertEqual((same["files"], same["state"]), ([], "unchanged"))

    def test_release_requires_explicit_commits_or_tags(self):
        self.git("tag", "v1")
        for flags in (("--head", "v1"), ("--base", "v1"),
                      ("--base", "main", "--head", "v1"),
                      ("--base", "v1", "--head", "missing"),
                      ("--base", "v1", "--head", "HEAD"),
                      ("--base", "v1", "--head", "v1^{}")):
            with self.subTest(flags=flags):
                run = self.cli("release", *flags)
                self.assertEqual(run.returncode, 2)
                self.assertEqual(run.stdout, "")
                self.assertIn("release review", run.stderr)

    def test_pr_comparison_starts_at_merge_base(self):
        self.git("checkout", "-qb", "topic")
        rename = "new name.py" if os.name == "nt" else "new\nname.py"
        (self.repo / "report.py").rename(self.repo / rename)
        self.commit("rename report")
        topic = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        (self.repo / "unrelated.py").write_text("main only\n", encoding="utf-8")
        self.commit("main-only change")
        result = self.result("pr", "--base", "main", "--head", "topic")
        self.assertEqual(result, {"mode": "pr", "base": self.baseline, "head": topic,
                                  "files": [rename, "report.py"], "state": "ready"})

    def test_scheduled_review_compares_last_reviewed_commit(self):
        (self.repo / "report.py").write_text("next version\n", encoding="utf-8")
        self.commit("modified report")
        head = self.git("rev-parse", "HEAD")
        changed = self.result("scheduled", "--base", self.baseline)
        self.assertEqual(changed, {"mode": "scheduled", "base": self.baseline, "head": head,
                                   "files": ["report.py"], "state": "ready"})
        unchanged = self.result("scheduled", "--base", head)
        self.assertEqual((unchanged["state"], unchanged["files"]), ("unchanged", []))

    def test_full_snapshot_uses_only_committed_paths(self):
        (self.repo / "report.py").unlink()
        (self.repo / "private-local.txt").write_text("local working file\n", encoding="utf-8")
        for mode in ("manual", "scheduled"):
            with self.subTest(mode=mode):
                result = self.result(mode)
                self.assertEqual(result, {"mode": mode, "base": None, "head": self.baseline,
                                          "files": ["report.py"], "state": "ready"})

    def test_invalid_scope_fails_instead_of_falling_back_to_full_snapshot(self):
        for flags, reason in (
            ((), "--base is required"),
            (("--base", "missing-ref"), "cannot resolve base"),
            (("--base=--all",), "cannot resolve base"),
        ):
            with self.subTest(flags=flags):
                run = self.cli("pr", *flags)
                self.assertEqual(run.returncode, 2)
                self.assertEqual(run.stdout, "")
                self.assertIn(reason, run.stderr)
