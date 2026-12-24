"""Commands are pasted in the folder the user is in, which is often not the top of the repository."""
import os
import subprocess
import unittest

import helpers
from gitsos import sandbox
from gitsos.detect import diagnose
from gitsos.repo import Repo


@unittest.skipIf(os.name == "nt", "runs the printed commands with /bin/sh")
class Subfolder(helpers.SandboxCase):
    def run_in(self, folder, finding, key):
        opt = next(o for o in finding.options if o.key == key)
        for step in opt.steps:
            if step.cmd:
                p = subprocess.run(["/bin/sh", "-c", step.cmd], cwd=folder, capture_output=True, text=True,
                                   env=dict(os.environ, **sandbox.IDENT))
                self.assertEqual(p.returncode, 0, "%s failed: %s" % (step.cmd, p.stderr))

    def conflict_in_src(self):
        """A merge conflict in src/app.py, plus a top-level app.py that must not be touched."""
        repo = self.make("clean")
        os.mkdir(os.path.join(repo, "src"))
        sandbox.commit(repo, "src/app.py", "v = 0\n", "Add src")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "src/app.py", "v = 'feature'\n", "Feature")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "src/app.py", "v = 'main'\n", "Main")
        sandbox.git(repo, "merge", "feature", check=False)
        return repo, os.path.join(repo, "src")

    def test_conflict_fix_works_from_the_folder_of_the_file(self):
        repo, src = self.conflict_in_src()
        f = next(x for x in diagnose(Repo(src)) if x.id == "merge")
        self.assertIn("git add -- app.py", [s.cmd for s in f.options[0].steps])
        sandbox.write(repo, "src/app.py", "v = 'both'\n")
        sandbox.write(repo, "app.py", "edited, not part of the merge\n")
        self.run_in(src, f, "finish")
        self.assertEqual(self.g(repo, "status", "--porcelain"), "M app.py")  # the top-level file was not staged
        self.assertNotIn("merge", self.ids(repo))

    def test_conflict_fix_works_from_a_sibling_folder(self):
        repo, _ = self.conflict_in_src()
        docs = os.path.join(repo, "docs")
        os.mkdir(docs)
        f = next(x for x in diagnose(Repo(docs)) if x.id == "merge")
        self.assertIn("git add -- ../src/app.py", [s.cmd for s in f.options[0].steps])
        sandbox.write(repo, "src/app.py", "v = 'both'\n")
        self.run_in(docs, f, "finish")
        self.assertNotIn("merge", self.ids(repo))

    def test_unstage_works_from_a_subfolder(self):
        repo = self.make("clean")
        os.mkdir(os.path.join(repo, "src"))
        sandbox.write(repo, "src/new.py", "x = 1\n")
        self.g(repo, "add", "--", "src/new.py")
        src = os.path.join(repo, "src")
        f = next(x for x in diagnose(Repo(src)) if x.id == "staged")
        self.run_in(src, f, "unstage")
        self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "")

    def test_paths_are_unchanged_at_the_top(self):
        repo = self.make("clean")
        os.mkdir(os.path.join(repo, "src"))
        sandbox.write(repo, "src/new.py", "x = 1\n")
        self.assertEqual(Repo(repo).status["untracked"], ["src/"])
        self.assertEqual(Repo(os.path.join(repo, "src")).status["untracked"], ["./"])

    def test_diff_relative_does_not_hide_conflicts(self):
        repo = self.make("merge-conflict")
        sub = os.path.join(repo, "sub")
        os.mkdir(sub)
        self.g(repo, "config", "diff.relative", "true")
        self.assertEqual(Repo(sub).conflicted_files(), ["../app.py"])


if __name__ == "__main__":
    unittest.main()
