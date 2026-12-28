import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts import check_publication as policy


ROOT = Path(__file__).resolve().parents[1]
ZERO = "0" * 40


class PublicationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        # Never inherit a caller's real Git index or working tree.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env["PATH"] = str(ROOT / ".venv/bin") + os.pathsep + self.env["PATH"]
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Local test")
        self.git("config", "core.hooksPath", ".git/hooks")
        self.git("config", "commit.gpgsign", "false")
        shutil.copy(ROOT / ".gitignore", self.root)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, env=self.env).decode().strip()

    def check(self, *args, stdin=""):
        return subprocess.run([sys.executable, str(ROOT / "scripts/check_publication.py"), *args],
                              cwd=self.root, env=self.env, input=stdin, text=True,
                              capture_output=True)

    def test_local_outputs_are_ignored_even_outside_data(self):
        for path in ("data/a.md", ".env.local", "local.pem", "voice.wav", "album.mp3",
                     "db.pkl", "archive.zip", "coverage.csv", "constelaciones.html"):
            self.assertEqual(self.git("check-ignore", path), path)

    def test_forced_add_and_renamed_recording_blocked(self):
        for path in ("recording.wav", "music_db/song_a.wav", "data/x.py", "local.py"):
            with self.subTest(path=path):
                target = self.root / path
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(b"RIFF\0audio")
                self.git("add", "-f", path)
                target.write_text("clean")
                result = self.check("staged")
                self.assertIn("Publication blocked", result.stderr)
                self.assertIn(path, result.stderr)
                self.git("rm", "-q", "-f", "--cached", path)

    def test_reject_local_paths_and_large_files(self):
        for text in ("/" + "Users/person/private", "x" * (policy.MAX_BYTES + 1)):
            (self.root / "demo.md").write_text(text)
            self.git("add", "demo.md")
            self.assertIn("demo.md", self.check("staged").stderr)

    def test_direct_push_to_main_blocked(self):
        result = self.check("push", "origin", stdin=f"HEAD {'1'*40} refs/heads/main {ZERO}\n")
        self.assertIn("review branch", result.stderr)

    def test_only_reviewed_workflow_path_is_allowed(self):
        self.assertTrue(policy.PUBLIC.fullmatch(".github/workflows/ci.yml"))
        self.assertFalse(policy.PUBLIC.fullmatch(".github/workflows/other.yml"))

    def test_only_lab_assets_are_allowed_and_cannot_replace_shell_with_trace(self):
        for name in ("docs/lab.html", "docs/lab.js", "docs/lab-mic.js", "docs/lab.css", "requirements-lab.txt"):
            self.assertTrue(policy.PUBLIC.fullmatch(name))
        for name in ("docs/lab-preview.html", "docs/other.js", "docs/lab-mic-dev.js", "requirements-local.txt"):
            self.assertFalse(policy.PUBLIC.fullmatch(name))
        path = Path("docs/lab.html")
        (self.root / path).parent.mkdir()
        (self.root / path).write_text((ROOT / path).read_text() + '<script id="trace"></script>')
        self.git("add", str(path))
        self.assertIn("interactive lab shell", self.check("staged").stderr)

    def test_generated_viewer_rejected_even_under_template_name(self):
        path = Path("docs/constellations.template.html")
        target = self.root / path
        target.parent.mkdir()
        source = (ROOT / path).read_text()
        target.write_text(source.replace("__TRACE__", '{"peaks":[[1,2]]}'))
        self.git("add", str(path))
        target.write_text(source)
        result = self.check("staged")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("generated trace", result.stderr)

    def test_push_checks_intermediate_commits(self):
        if not shutil.which("gitleaks", path=self.env["PATH"]):
            self.skipTest("Requires Gitleaks")
        (self.root / "index.pkl").write_text("private")
        self.git("add", "-f", "index.pkl")
        self.git("commit", "-qm", "first")
        self.git("rm", "--cached", "index.pkl")
        self.git("commit", "-qm", "second")
        head = self.git("rev-parse", "HEAD")
        result = self.check("push", "origin", stdin=f"HEAD {head} refs/heads/review {ZERO}\n")
        self.assertIn("index.pkl", result.stderr)

    def test_secret_in_index_rejected_even_if_worktree_clean(self):
        if not shutil.which("gitleaks", path=self.env["PATH"]):
            self.skipTest("Requires Gitleaks")
        path = self.root / "settings.py"
        path.write_text("enabled = True")
        self.git("add", path.name)
        self.assertEqual(self.check("staged").returncode, 0)
        examples = [
            ("ghp_" + "A1bc2D" * 6, "Possible GitHub token"),
            ("glpat-" + "A01bcD2EFG34hij5KL6m", "gitleaks"),
        ]
        for fake, reason in examples:
            path.write_text(f'token = "{fake}"')
            self.git("add", path.name)
            path.write_text("enabled = True")
            result = self.check("staged")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(reason, result.stderr)
            self.assertNotIn(fake, result.stderr + result.stdout)
