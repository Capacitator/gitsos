"""Every scenario is a real git repository; each must be diagnosed as described."""
import os
import time
import unittest
from unittest import mock

import helpers
from gitsos import sandbox
from gitsos.render import render_json, render_text
from gitsos.repo import NotARepo, Repo


class Diagnosis(helpers.SandboxCase):
    def test_clean_repo_has_no_blocking_findings(self):
        repo = self.make("clean")
        self.assertEqual([f for f in self.findings(repo) if f.severity in ("stuck", "careful")], [])
        self.assertEqual(self.ids(repo), [])

    def test_reset_hard_finds_the_lost_commits(self):
        repo = self.make("reset-hard")
        f = self.get(repo, "lost-commits")
        self.assertIn("Add filters", f.title)
        self.assertIn("2 commits", f.title)
        self.assertIn("reset", f.why)

    def test_deleted_branch_finds_unmerged_work(self):
        repo = self.make("deleted-branch")
        self.assertIn("Add refunds", self.get(repo, "lost-commits").title)

    def test_detached_with_commits_is_careful(self):
        repo = self.make("detached-work")
        self.assertEqual(self.get(repo, "detached-head").severity, "careful")

    def test_detached_without_commits_is_only_a_tip(self):
        repo = self.make("clean")
        self.g(repo, "checkout", "-q", "HEAD~1")
        self.assertEqual(self.get(repo, "detached-head").severity, "tip")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_merge_conflict(self):
        repo = self.make("merge-conflict")
        f = self.get(repo, "merge")
        self.assertEqual(f.severity, "stuck")
        self.assertIn("app.py", str(f.options[0].steps[1].cmd))

    def test_rebase_conflict_mentions_swapped_ours_theirs(self):
        repo = self.make("rebase-conflict")
        f = self.get(repo, "rebase")
        self.assertIn("step 2 of 2", f.why)
        self.assertIn("swapped", f.why)
        self.assertNotIn("detached-head", self.ids(repo))
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_cherry_pick_conflict(self):
        self.get(self.make("cherry-pick-conflict"), "cherry-pick")

    def test_bisect(self):
        repo = self.make("bisect")
        self.get(repo, "bisect")
        self.assertNotIn("detached-head", self.ids(repo))

    def test_diverged(self):
        f = self.get(self.make("diverged"), "diverged")
        self.assertIn("force", f.why)

    def test_amend_after_push(self):
        repo = self.make("rewritten-after-push")
        self.assertIn("non-fast-forward", self.get(repo, "rewritten-after-push").why)
        self.assertNotIn("diverged", self.ids(repo))

    def test_new_message_after_push(self):
        repo = self.make("rewritten-after-push")
        self.g(repo, "reset", "-q", "--hard", "origin/feature")
        self.g(repo, "commit", "-q", "--amend", "-m", "Add a search function")
        self.assertIn("rewritten-after-push", self.ids(repo))

    def test_rebase_after_push(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "a.py", "a\n", "Add a")
        sandbox.commit(repo, "b.py", "b\n", "Add b")
        self.g(repo, "push", "-q", "-u", "origin", "feature")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "c.py", "c\n", "Add c")
        self.g(repo, "switch", "-q", "feature")
        self.g(repo, "rebase", "-q", "main")
        self.assertIn("rewritten-after-push", self.ids(repo))
        self.assertNotIn("diverged", self.ids(repo))

    def test_someone_elses_commit_is_never_called_an_old_version(self):
        # a teammate added a commit on top of the version you amended, and you fetched it
        repo = self.make("rewritten-after-push")
        mate = sandbox.other_clone(self.dest, os.path.join(self.dest, "origin.git"))
        self.g(mate, "switch", "-q", "feature")
        sandbox.commit(mate, "docs.md", "# docs\n", "Add docs")
        self.g(mate, "push", "-q")
        self.g(repo, "fetch", "-q")
        self.assertIn("diverged", self.ids(repo))
        self.assertNotIn("rewritten-after-push", self.ids(repo))
        # even when it was checked out here once
        mine = self.g(repo, "rev-parse", "HEAD")
        self.g(repo, "reset", "-q", "--hard", "origin/feature")
        self.g(repo, "reset", "-q", "--hard", mine)
        self.assertIn("diverged", self.ids(repo))
        self.assertNotIn("rewritten-after-push", self.ids(repo))

    def test_teammate_amended_your_commit(self):
        # an amend keeps your name, date and subject, and git's --cherry-pick ignores whitespace changes
        for what, text in (("content", "def search(q):\n    return [q, 1]\n"),
                           ("indentation", "def search(q):\n  return []\n")):
            with self.subTest(what):
                repo = self.make("rewritten-after-push")
                self.g(repo, "reset", "-q", "--hard", "origin/feature")
                mate = sandbox.other_clone(self.dest, os.path.join(self.dest, "origin.git"))
                self.g(mate, "switch", "-q", "feature")
                sandbox.write(mate, "search.py", text)
                with mock.patch.dict(sandbox.IDENT, GIT_COMMITTER_NAME="Mate", GIT_COMMITTER_EMAIL="mate@example.com"):
                    self.g(mate, "commit", "-q", "-a", "--amend", "--no-edit")
                self.g(mate, "push", "-q", "--force")
                self.g(repo, "fetch", "-q")
                self.g(repo, "checkout", "-q", "origin/feature")  # only to look at it
                self.g(repo, "switch", "-q", "feature")
                self.assertIn("diverged", self.ids(repo))
                self.g(repo, "commit", "-q", "--amend", "-m", "Add a search function")
                self.assertIn("diverged", self.ids(repo))
                self.assertNotIn("rewritten-after-push", self.ids(repo))

    def test_your_own_newer_version_from_another_computer(self):
        repo = self.make("rewritten-after-push")
        self.g(repo, "reset", "-q", "--hard", "origin/feature")
        laptop = sandbox.other_clone(self.dest, os.path.join(self.dest, "origin.git"))
        self.g(laptop, "switch", "-q", "feature")
        sandbox.write(laptop, "search.py", "def search(q):\n    return sorted(q)\n")
        later = "%d +0000" % (time.time() + 60)
        with mock.patch.dict(sandbox.IDENT, GIT_COMMITTER_DATE=later):
            self.g(laptop, "commit", "-q", "-a", "--amend", "--no-edit")
            self.g(laptop, "push", "-q", "--force")
            self.g(repo, "fetch", "-q")
            self.g(repo, "checkout", "-q", "origin/feature")
            self.g(repo, "switch", "-q", "feature")
        self.assertIn("diverged", self.ids(repo))
        self.assertNotIn("rewritten-after-push", self.ids(repo))

    def test_rewritten_against_a_local_upstream_is_not_about_a_server(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "topic", "--track", "main")
        self.g(repo, "commit", "-q", "--amend", "-m", "Add more tests")
        self.assertNotIn("rewritten-after-push", self.ids(repo))

    def test_dropping_a_pushed_commit_is_not_a_rewrite(self):
        repo = self.make("clean")
        self.g(repo, "reset", "-q", "--hard", "HEAD~1")
        sandbox.commit(repo, "other.py", "x\n", "Something else")
        self.assertIn("diverged", self.ids(repo))
        self.assertNotIn("rewritten-after-push", self.ids(repo))

    def test_behind(self):
        self.assertIn("2 new commits", self.get(self.make("behind"), "behind").title)

    def test_wrong_branch_is_only_a_tip(self):
        f = self.get(self.make("wrong-branch"), "commits-on-main")
        self.assertEqual(f.severity, "tip")

    def test_lock_file(self):
        self.get(self.make("lock-file"), "index-lock")

    def test_amend_is_not_reported_as_lost(self):
        repo = self.make("amended")
        self.assertNotIn("lost-commits", self.ids(repo))
        self.assertIn("amended", self.get(repo, "last-action").title)

    def test_amend_copy_shown_on_request(self):
        repo = self.make("amended")
        self.assertIn("lost-commits", self.ids(repo, include_copies=True))

    def test_dropped_stash_needs_deep(self):
        repo = self.make("dropped-stash")
        self.assertNotIn("dropped-stash", self.ids(repo))
        self.assertIn("half-finished idea", self.get(repo, "dropped-stash", deep=True).title)

    def test_staged_mistake(self):
        f = self.get(self.make("staged-mistake"), "staged")
        self.assertIn("2 files", f.title)

    def test_normal_rebase_does_not_look_like_lost_work(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "a.py", "a\n", "Add a")
        sandbox.commit(repo, "b.py", "b\n", "Add b")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "c.py", "c\n", "Add c")
        self.g(repo, "switch", "-q", "feature")
        self.g(repo, "rebase", "-q", "main")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_old_commits_beyond_the_window_are_ignored(self):
        repo = self.make("reset-hard")
        r = Repo(repo, now=Repo(repo).now + 40 * 86400)
        from gitsos.detect import diagnose
        self.assertNotIn("lost-commits", [f.id for f in diagnose(r)])


class EdgeCases(helpers.SandboxCase):
    def test_not_a_repo(self):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, d)
        with self.assertRaises(NotARepo):
            Repo(d)

    def test_repo_without_commits(self):
        import tempfile, shutil
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        sandbox.git(d, "init", "-q")
        r = Repo(d)
        self.assertEqual(self.ids(d), [])
        self.assertIn("No commits yet", render_text(r, []))

    def test_works_from_a_subfolder(self):
        repo = self.make("reset-hard")
        os.mkdir(os.path.join(repo, "sub"))
        self.assertIn("lost-commits", self.ids(os.path.join(repo, "sub")))

    def test_gitsos_never_writes_to_the_repository(self):
        repo = self.make("rebase-conflict")
        def snapshot():
            out = {}
            for root, _, files in os.walk(repo):
                for n in files:
                    p = os.path.join(root, n)
                    st = os.stat(p)
                    out[p] = (st.st_size, st.st_mtime_ns)
            return out
        before = snapshot()
        for deep in (False, True):
            render_text(Repo(repo), self.findings(repo, deep=deep))
        self.assertEqual(before, snapshot())

    def test_only_read_only_git_commands_are_allowed(self):
        from gitsos.git import run
        with self.assertRaises(ValueError):
            run(".", "reset", "--hard")

    def test_every_scenario_renders_as_text_and_json(self):
        import json
        for name in sandbox.SCENARIOS:
            with self.subTest(name):
                repo = self.make(name)
                r = Repo(repo)
                fs = self.findings(repo, deep=True)
                self.assertTrue(render_text(r, fs, color=True))
                json.loads(render_json(r, fs))


if __name__ == "__main__":
    unittest.main()
