"""Every scenario is a real git repository; each must be diagnosed as described."""
import os
import pathlib
import subprocess
import sys
import time
import unittest
from unittest import mock

import helpers
from gitsos import git, sandbox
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
        self.assertRegex(f.why, r"^The newest, [0-9a-f]{7,} \([^)]+\), is not on any branch")
        one = self.make("wrong-branch")
        self.g(one, "reset", "-q", "--hard", "HEAD~1")
        self.assertRegex(self.get(one, "lost-commits").why, r"^Commit [0-9a-f]{7,} \([^)]+\) is not on any branch")

    def test_deleted_branch_finds_unmerged_work(self):
        repo = self.make("deleted-branch")
        self.assertIn("Add refunds", self.get(repo, "lost-commits").title)

    def test_squash_merged_branch_is_not_lost(self):
        repo = self.make("squash-merged")
        self.assertNotIn("lost-commits", self.ids(repo))
        finding = self.get(repo, "lost-commits", include_copies=True)
        self.assertIn("Return a result", finding.title)
        self.assertIn("2 commits", finding.title)

    def test_partial_squash_does_not_hide_unmerged_work(self):
        repo = self.make("squash-merged")
        self.g(repo, "checkout", "-q", "HEAD~2")
        sandbox.commit(repo, "search.py", "RESULTS = ['hello']\n", "Implement search")
        sandbox.commit(repo, "filters.py", "FILTERS = []\n", "Implement filters")
        self.g(repo, "switch", "-q", "main")
        self.assertIn("Implement filters", self.get(repo, "lost-commits").title)

    def test_later_edit_of_a_merged_file_is_quiet(self):
        repo = self.make("squash-merged")
        sandbox.commit(repo, "search.py", "RESULTS = []\n", "Replace search results")
        self.assertNotIn("lost-commits", self.ids(repo))  # the squash commit still has the old version

    def test_later_edit_does_not_hide_unmatched_work(self):
        repo = self.make("squash-merged")
        # rewrite the squash itself, so that no commit has the branch's version any more
        sandbox.write(repo, "search.py", "RESULTS = []\n")
        self.g(repo, "add", "search.py")
        self.g(repo, "commit", "-q", "--amend", "-m", "Add search feature")
        self.assertIn("Return a result", self.get(repo, "lost-commits").title)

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
        self.assertNotIn("modify-delete", self.ids(repo))
        self.assertEqual(f.why, "A merge is waiting for you, with conflicting changes from both sides in 1 file. "
                         "In the files, the part between <<<<<<< HEAD and ======= is YOUR branch, the part "
                         "after ======= is the incoming branch.")
        self.assertEqual(f.options[0].steps[0].note, "open each conflicted file and look for the lines <<<<<<<, "
                         "======= and >>>>>>>; keep the version you want and delete those three marker lines")

    def test_modify_delete(self):
        repo = self.make("modify-delete")
        self.assertIn("Your branch deleted", self.get(repo, "modify-delete").why)
        self.assertNotIn("<<<<<<<", str(self.findings(repo)))
        self.g(repo, "merge", "--abort")
        self.assertNotIn("modify-delete", self.ids(repo))
        self.g(repo, "switch", "feature")
        sandbox.git(repo, "merge", "main", check=False)
        self.assertIn("The incoming branch deleted", self.get(repo, "modify-delete").why)
        self.g(repo, "merge", "--abort")
        sandbox.git(repo, "rebase", "main", check=False)
        self.assertIn("The branch you are rebasing onto deleted", self.get(repo, "modify-delete").why)

    def test_no_repository_up_to_the_mount_point(self):
        said = "fatal: not a git repository (or any parent up to mount point /home)\nStopping at filesystem boundary."
        with mock.patch("gitsos.repo.run", return_value=(128, "", said)), self.assertRaisesRegex(NotARepo, "^not inside a git"):
            Repo(os.curdir)

    def test_conflicts_that_leave_no_note(self):
        """`git commit` refuses in all of these, so "Nothing looks wrong" would be false."""
        for cmd in (("merge", "--squash", "feature"), ("cherry-pick", "-n", "feature~1"), ("checkout", "-m", "feature")):
            with self.subTest(cmd):
                repo = self.make("squash-conflict")
                self.g(repo, "reset", "-q", "--merge")
                if cmd[0] == "checkout":
                    sandbox.write(repo, "app.py", "def greet():\n    return 'edited'\n")
                sandbox.git(repo, *cmd, check=False)
                # newer versions of git keep a stash for `checkout -m`
                self.assertIn(self.ids(repo), (["unresolved"], ["stash-conflict"]) if cmd[0] == "checkout" else (["unresolved"],))
                if cmd[0] == "checkout" and "unresolved" in self.ids(repo):
                    text = pathlib.Path(repo, "app.py").read_text()
                    self.assertIn("'edited'", text.split("=======")[1].split(">>>>>>> local")[0])
        self.assertNotIn("unresolved", self.ids(self.make("merge-conflict")))
        self.assertNotIn("unresolved", self.ids(self.make("stash-conflict")))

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

    def test_carriage_return_in_a_pushed_subject(self):
        repo = self.make("rewritten-after-push")
        self.g(repo, "commit", "-q", "--amend", "-m", "one\rtwo")
        self.g(repo, "push", "-q", "--force")
        sandbox.write(repo, "search.py", "x\n")
        self.g(repo, "commit", "-q", "-a", "--amend", "--no-edit")
        self.assertIn("diverged", self.ids(repo))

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

    def lose_one_commit(self, repo):
        """One commit on a branch, main moves on from the same parent, the branch is deleted."""
        self.g(repo, "switch", "-q", "-c", "feature")
        with mock.patch.dict(sandbox.IDENT, GIT_AUTHOR_DATE="2024-01-01T00:00:00"):
            sandbox.commit(repo, "pay.py", "pay\n", "Add payments")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "docs.md", "# docs\n", "Add docs")
        self.g(repo, "branch", "-D", "feature")

    def test_deleted_branch_with_one_commit_is_lost(self):
        repo = self.make("clean")
        self.lose_one_commit(repo)
        f = self.get(repo, "lost-commits")
        self.assertIn("1 commit that", f.title)
        self.assertIn("Add payments", f.title)
        self.run_option(repo, f, "rescue")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_deleted_branch_with_one_amended_commit_is_lost_once(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        with mock.patch.dict(sandbox.IDENT, GIT_AUTHOR_DATE="2024-01-01T00:00:00"):
            sandbox.commit(repo, "pay.py", "pay\n", "Add paymets")
        self.g(repo, "commit", "-q", "--amend", "-m", "Add payments")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "docs.md", "# docs\n", "Add docs")
        self.g(repo, "branch", "-D", "feature")
        self.assertEqual([f.title[-14:] for f in self.findings(repo) if f.id == "lost-commits"], ["'Add payments'"])

    def test_one_commit_dropped_by_reset_is_lost_after_new_work(self):
        repo = self.make("clean")
        with mock.patch.dict(sandbox.IDENT, GIT_AUTHOR_DATE="2024-01-01T00:00:00"):
            sandbox.commit(repo, "pay.py", "pay\n", "Add payments")
        self.g(repo, "reset", "-q", "--hard", "HEAD~1")
        sandbox.commit(repo, "docs.md", "# docs\n", "Add docs")
        self.assertIn("Add payments", self.get(repo, "lost-commits").title)

    def test_lost_commit_with_a_common_subject_is_reported(self):
        repo = self.make("clean")
        with mock.patch.dict(sandbox.IDENT, GIT_AUTHOR_DATE="2024-01-01T00:00:00"):
            sandbox.commit(repo, "a.py", "a\n", "wip")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "pay.py", "pay\n", "wip")
        self.g(repo, "switch", "-q", "main")
        self.g(repo, "branch", "-q", "-D", "feature")
        self.assertIn("'wip'", self.get(repo, "lost-commits").title)

    def test_moving_the_branch_is_only_offered_when_it_leaves_nothing_behind(self):
        self.assertEqual([o.key for o in self.get(self.make("reset-hard"), "lost-commits").options], ["rescue", "reset-to"])
        repo = self.make("clean")
        self.lose_one_commit(repo)  # main has a new commit, which is not in the lost work
        self.assertEqual([o.key for o in self.get(repo, "lost-commits").options], ["rescue"])

    def test_the_old_first_commit_is_quiet_after_a_rebase_of_everything(self):
        repo = self.make("clean")
        self.g(repo, "remote", "remove", "origin")
        self.g(repo, "switch", "-q", "--orphan", "new")
        sandbox.commit(repo, "a.py", "a\n", "First")
        sandbox.commit(repo, "b.py", "b\n", "Second")
        old = self.g(repo, "rev-list", "HEAD").split()
        self.g(repo, "rebase", "-q", "--root", "--signoff")
        self.assertFalse({t["sha"] for t in Repo(repo).lost_tips()} & set(old))

    def test_replaced_commits_are_quiet_after_main_moves_on(self):
        # every way here gives the commit a new message, so the subject cannot be what hides it
        reword = {"GIT_SEQUENCE_EDITOR": "sed -i.bak 's/^pick/reword/'", "GIT_EDITOR": "echo Reworded >"}
        ways = {
            "amend": lambda r: self.g(r, "commit", "-q", "--amend", "-m", "New name"),
            "amend twice, other content": lambda r: (
                sandbox.write(r, "pay.py", "x\n"), self.g(r, "commit", "-q", "-a", "--amend", "-m", "New"),
                sandbox.write(r, "pay.py", "y\n"), self.g(r, "commit", "-q", "-a", "--amend", "-m", "Newer")),
            "amend with a new author": lambda r: self.g(
                r, "commit", "-q", "--amend", "-m", "New name", "--author=B <b@example.com>", "--date=2023-01-01T00:00:00"),
            "reword in a rebase": lambda r: self.g(r, "rebase", "-q", "-i", "HEAD~1"),
            "undo, then commit again": lambda r: (
                self.g(r, "reset", "-q", "--soft", "HEAD~1"),
                self.g(r, "commit", "-q", "-m", "New name", "--date=2023-01-01T00:00:00")),
        }
        for what, change in ways.items():
            with self.subTest(what):
                repo = self.make("clean")
                self.g(repo, "switch", "-q", "-c", "feature")
                sandbox.commit(repo, "pay.py", "pay\n", "Old name")
                with mock.patch.dict(sandbox.IDENT, reword):
                    change(repo)
                self.assertNotIn("Old name", self.g(repo, "log", "--format=%s"))
                self.assertNotIn("lost-commits", self.ids(repo))
                self.g(repo, "switch", "-q", "main")
                sandbox.commit(repo, "docs.md", "# docs\n", "Add docs")
                self.assertNotIn("lost-commits", self.ids(repo))

    def feature_and_main(self):
        """Two commits on `feature`, made a day apart as in real life, and one on main that they do not have."""
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        for i, name in enumerate(("One", "Two", "Three")):
            sandbox.write(repo, name + ".py", name + "\n")
            self.g(repo, "add", name + ".py")
            self.g(repo, "commit", "-qm", name, "--date=2023-01-0%dT00:00:00" % (i + 1))
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "docs.md", "# docs\n", "Add docs")
        self.g(repo, "switch", "-q", "feature")
        return repo

    def test_a_rebased_branch_that_still_exists_is_quiet(self):
        for todo in ("", "s/^pick/reword/", "2s/^pick/fixup/", "2s/^pick/squash/"):
            for leave in (False, True):
                with self.subTest(todo, leave=leave):
                    repo = self.feature_and_main()
                    with mock.patch.dict(sandbox.IDENT, {"GIT_SEQUENCE_EDITOR": "sed -i.bak '%s'" % todo,
                                                         "GIT_EDITOR": "sed -i.bak '1s/^/New /'"}):
                        self.g(repo, "rebase", "-q", "-i", "main")
                    if leave:
                        self.g(repo, "switch", "-q", "main")
                    self.assertNotIn("lost-commits", self.ids(repo))

    def test_a_commit_dropped_in_a_rebase_is_found(self):
        for todo in ("2d", "2d;s/^pick/reword/", "2d;3s/^pick/fixup/", "3d"):
            with self.subTest(todo):
                repo = self.feature_and_main()
                with mock.patch.dict(sandbox.IDENT, {"GIT_SEQUENCE_EDITOR": "sed -i.bak '%s'" % todo,
                                                     "GIT_EDITOR": "sed -i.bak '1s/^/New /'"}):
                    self.g(repo, "rebase", "-q", "-i", "main")
                self.assertIn("lost-commits", self.ids(repo))

    def test_a_branch_made_into_one_commit_is_quiet_from_main(self):
        repo = self.feature_and_main()
        self.g(repo, "reset", "-q", "--soft", self.g(repo, "merge-base", "main", "HEAD"))
        self.g(repo, "commit", "-qm", "All in one")
        self.g(repo, "switch", "-q", "main")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_many_squash_merged_branches_are_quiet_and_cheap(self):
        repo = self.make("clean")
        for i in range(5):
            self.g(repo, "switch", "-qc", "topic%d" % i)
            for j in range(2):
                sandbox.commit(repo, "t%d_%d.py" % (i, j), "x%d\n" % i, "Step %d %d" % (i, j))
            self.g(repo, "switch", "-q", "main")
            self.g(repo, "merge", "-q", "--squash", "topic%d" % i)
            self.g(repo, "commit", "-qm", "Topic %d" % i)
            self.g(repo, "branch", "-qD", "topic%d" % i)
            sandbox.commit(repo, "t%d_0.py" % i, "later\n", "Later %d" % i)
        with mock.patch("gitsos.repo.run", side_effect=git.run) as calls:
            self.assertEqual(Repo(repo).lost_tips(), [])
        logs = [c for c in calls.call_args_list if "log" in c.args and "--name-only" in c.args]
        self.assertEqual(len(logs), 1)

    def test_undone_merge_is_quiet(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "f.py", "f\n", "Feature work")
        self.g(repo, "switch", "-q", "main")
        self.g(repo, "merge", "-q", "--no-ff", "--no-edit", "feature")
        self.g(repo, "reset", "-q", "--merge", "HEAD~1")
        sandbox.commit(repo, "docs.md", "# docs\n", "Add docs")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_dropped_stash_needs_deep(self):
        repo = self.make("dropped-stash")
        self.assertNotIn("dropped-stash", self.ids(repo))
        self.assertIn("half-finished idea", self.get(repo, "dropped-stash", deep=True).title)

    def test_stashes_in_the_list_are_not_called_dropped(self):
        repo = self.make("clean")
        for i in range(3):
            sandbox.write(repo, "app.py", "idea %d\n" % i)
            self.g(repo, "stash")
        self.assertNotIn("dropped-stash", self.ids(repo, deep=True))
        self.g(repo, "stash", "drop", "stash@{1}")
        self.assertEqual(self.ids(repo, deep=True).count("dropped-stash"), 1)

    def test_branch_deleted_on_the_server_is_not_called_new(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "topic")
        self.assertIn("no-upstream", self.ids(repo))
        self.g(repo, "push", "-q", "-u", "origin", "topic")
        self.g(repo, "push", "-q", "origin", ":topic")
        self.assertNotIn("no-upstream", self.ids(repo))
        self.assertIn("not on the server", render_text(Repo(repo), []))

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

    def test_stash_conflict(self):
        repo = self.make("stash-conflict")
        f = self.get(repo, "stash-conflict")
        self.assertEqual(f.severity, "stuck")
        self.assertEqual([o.key for o in f.options], ["resolve", "theirs", "undo", "drop"])
        # tips whose commands git refuses while a file is conflicted
        self.assertEqual(self.ids(repo), ["stash-conflict"])

    def test_stash_conflict_names_the_right_stash(self):
        repo = self.make("stash-conflict")
        self.g(repo, "reset", "-q", "--hard")
        sandbox.write(repo, "login.py", "newer\n")
        self.g(repo, "stash", "push", "-q")
        sandbox.git(repo, "stash", "apply", "stash@{1}", check=False)
        self.assertEqual(self.get(repo, "stash-conflict").options[-1].steps[-1].cmd, "git stash drop 'stash@{1}'")

    def test_stash_conflict_does_not_guess_between_two_stashes(self):
        # both stashes change app.py the same way, but only the newer one has the work in login.py
        repo = self.make("clean")
        sandbox.write(repo, "app.py", "idea\n")
        self.g(repo, "stash", "push", "-q")
        self.g(repo, "stash", "apply")
        sandbox.write(repo, "login.py", "more work\n")
        self.g(repo, "stash", "push", "-q")
        sandbox.commit(repo, "app.py", "main\n", "Change")
        sandbox.git(repo, "stash", "pop", "stash@{1}", check=False)
        drop = self.get(repo, "stash-conflict").options[-1]
        self.assertEqual([s.cmd for s in drop.steps], [None])
        self.assertIn("more than one stash", drop.steps[0].note)

    def test_stash_conflict_warns_about_untracked_files(self):
        repo = self.make("clean")
        sandbox.write(repo, "app.py", "idea\n")
        sandbox.write(repo, "new.txt", "only in the stash\n")
        self.g(repo, "stash", "push", "-q", "-u")
        sandbox.write(repo, "new.txt", "in the way\n")
        sandbox.commit(repo, "app.py", "main\n", "Change")
        sandbox.git(repo, "stash", "pop", check=False)
        self.assertIn("untracked", self.get(repo, "stash-conflict").options[-1].steps[0].note)

    @unittest.skipIf(os.name == "nt", "Windows does not allow this file name")
    def test_stash_conflict_with_a_control_character_in_the_name(self):
        # printed as "a?b", which also matches aXb, so `git checkout --theirs` would throw away edits in there
        repo = self.make("clean")
        sandbox.commit(repo, "a\x01b", "old\n", "Add")
        sandbox.write(repo, "a\x01b", "stash\n")
        self.g(repo, "stash", "push", "-q")
        sandbox.commit(repo, "a\x01b", "main\n", "Change")
        sandbox.git(repo, "stash", "pop", check=False)
        self.assertEqual([o.key for o in self.get(repo, "stash-conflict").options], ["resolve", "undo", "drop"])

    def test_stash_conflict_with_a_file_the_stash_deleted(self):
        repo = self.make("clean")
        self.g(repo, "rm", "-q", "app.py")
        self.g(repo, "stash", "push", "-q")
        sandbox.commit(repo, "app.py", "changed\n", "Change")
        sandbox.git(repo, "stash", "pop", check=False)
        # `git checkout --theirs` would fail: there is no such version
        self.assertEqual([o.key for o in self.get(repo, "stash-conflict").options], ["resolve", "undo", "drop"])

    def test_stash_conflict_with_a_renamed_file(self):
        repo = self.make("clean")
        text = "".join("line %d\n" % i for i in range(20))
        sandbox.commit(repo, "old.txt", text, "Add text")
        sandbox.write(repo, "old.txt", text.replace("line 5\n", "stash\n"))
        self.g(repo, "stash", "push", "-q")
        self.g(repo, "mv", "old.txt", "new.txt")
        sandbox.write(repo, "new.txt", text.replace("line 5\n", "main\n"))
        self.g(repo, "commit", "-q", "-a", "-m", "Rename")
        sandbox.git(repo, "stash", "pop", check=False)
        self.assertIn("stash-conflict", self.ids(repo))

    def test_other_conflicts_are_not_blamed_on_a_stash(self):
        # a squash merge also leaves conflicted files and no operation; the stash in the list is about something else
        repo = self.make("merge-conflict")
        self.g(repo, "merge", "--abort")
        sandbox.write(repo, "app.py", "unrelated idea\n")
        self.g(repo, "stash", "push", "-q")
        sandbox.git(repo, "merge", "--squash", "feature", check=False)
        self.assertEqual(Repo(repo).status["conflicted"], ["app.py"])
        self.assertNotIn("stash-conflict", self.ids(repo))

    def test_merge_conflict_with_a_stash_is_only_a_merge(self):
        repo = self.make("merge-conflict")
        self.g(repo, "merge", "--abort")
        sandbox.write(repo, "login.py", "idea\n")
        self.g(repo, "stash", "push", "-q")
        sandbox.git(repo, "merge", "feature", check=False)
        self.assertIn("merge", self.ids(repo))
        self.assertNotIn("stash-conflict", self.ids(repo))

    def test_stash_that_applied_cleanly_is_quiet(self):
        repo = self.make("clean")
        sandbox.write(repo, "app.py", "idea\n")
        self.g(repo, "stash", "push", "-q")
        self.g(repo, "stash", "apply")
        self.assertNotIn("stash-conflict", self.ids(repo))


class SquashMerged(helpers.SandboxCase):
    """Quiet when the whole branch is in main, loud when anything at all is missing."""

    def squash(self, repo, change=None, msg="Feature (#1)", more=None):
        """Squash-merge 'feature' into main, optionally edit the result, commit more on feature, delete it."""
        self.g(repo, "switch", "-q", "main")
        self.g(repo, "merge", "-q", "--squash", "feature")
        if change:
            change()
        self.g(repo, "commit", "-q", "-m", msg)
        if more:
            self.g(repo, "switch", "-q", "feature")
            more()
            self.g(repo, "switch", "-q", "main")
        self.g(repo, "branch", "-D", "feature")

    def feature(self, *files):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        for i, (name, data) in enumerate(files):
            self.put(repo, name, data)
            self.g(repo, "commit", "-q", "-m", "Step %d" % i)
        return repo

    def put(self, repo, name, data):
        with open(os.path.join(repo, name), "wb") as f:
            f.write(data)
        self.g(repo, "add", "--", name)

    def test_squash_merged_branch_is_quiet(self):
        repo = self.make("squash-merged-pr")
        self.assertEqual([f.id for f in self.findings(repo) if f.severity != "tip"], [])
        self.assertIn("lost-commits", self.ids(repo, include_copies=True))

    def test_quiet_from_a_subfolder_and_with_odd_config(self):
        repo = self.make("squash-merged-pr")
        for k, v in (("diff.relative", "true"), ("diff.noprefix", "true"), ("color.ui", "always"),
                     ("diff.external", "false"), ("log.showSignature", "true"), ("diff.renames", "copies")):
            self.g(repo, "config", k, v)
        sub = os.path.join(repo, "sub")
        os.mkdir(sub)
        self.assertNotIn("lost-commits", self.ids(sub))

    def test_only_the_newest_copies_are_compared(self):
        """A lost commit with 60 old copies on top of it: that many comparisons would take seconds."""
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "--detach", "HEAD~1")
        sandbox.commit(repo, "lost.py", "x\n", "Really lost")
        self.g(repo, "commit", "-q", "--amend", "--no-edit", "--date", "2026-01-01T03:04:05+0000")
        # same subject, person and date: all 60 look like old copies of the one on main
        wip = ("commit", "-q", "--allow-empty", "-m", "wip", "--date", "2026-01-02T03:04:05+0000")
        for _ in range(60):
            self.g(repo, *wip)
        self.g(repo, "switch", "-q", "main")
        self.g(repo, *wip)
        with mock.patch.object(Repo, "squashed_into", autospec=True, return_value=None) as compared:
            self.assertEqual([t["subject"] for t in Repo(repo).lost_tips()], ["Really lost"])
        self.assertLess(compared.call_count, 8)

    def test_quiet_when_only_the_server_has_the_squash(self):
        repo = self.make("squash-merged-pr")
        self.g(repo, "reset", "-q", "--hard", "HEAD~2")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_quiet_when_the_squash_reuses_the_last_subject(self):
        repo = self.feature(("a.py", b"a\n"), ("b.py", b"b\n"), ("c.py", b"c\n"))
        self.squash(repo, msg="Step 2")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_quiet_when_main_moved_lines_in_the_same_file(self):
        body = b"".join(b"line %d\n" % i for i in range(40))
        repo = self.make("clean")
        self.put(repo, "f.txt", body)
        self.g(repo, "commit", "-q", "-m", "Add f")
        self.g(repo, "switch", "-q", "-c", "feature")
        self.put(repo, "f.txt", body.replace(b"line 30\n", b"line thirty\n"))
        self.g(repo, "commit", "-q", "-m", "Spell out 30")
        self.put(repo, "g.txt", b"g\n")
        self.g(repo, "commit", "-q", "-m", "Add g")
        self.g(repo, "switch", "-q", "main")
        self.put(repo, "f.txt", b"new top\n" + body)
        self.g(repo, "commit", "-q", "-m", "Add a top line")
        self.squash(repo)
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_quiet_when_the_branch_landed_in_pieces(self):
        repo = self.feature(("a.py", b"a\n"), ("b.py", b"b\n"))
        self.g(repo, "switch", "-q", "main")
        for name in ("a.py", "b.py"):
            self.g(repo, "checkout", "-q", "feature", "--", name)
            self.g(repo, "commit", "-q", "-m", "Take " + name)
        self.g(repo, "branch", "-D", "feature")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_quiet_when_the_squash_also_has_another_file(self):
        repo = self.feature(("a.py", b"a\n"), ("b.py", b"b\n"))
        self.squash(repo, change=lambda: self.put(repo, "CHANGELOG", b"new\n"))
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_missing_file_mode_is_still_lost(self):
        repo = self.feature(("a.py", b"a\n"), ("run.sh", b"x\n"))
        self.g(repo, "update-index", "--chmod=+x", "run.sh")
        self.g(repo, "commit", "-q", "-m", "Make it executable")
        self.g(repo, "reset", "-q", "--hard")
        self.squash(repo, change=lambda: self.g(repo, "update-index", "--chmod=-x", "run.sh"))
        self.assertIn("Make it executable", self.get(repo, "lost-commits").title)

    def test_commit_made_after_the_squash_is_still_lost(self):
        repo = self.feature(("a.py", b"a\n"), ("b.py", b"b\n"))
        self.squash(repo, more=lambda: sandbox.commit(repo, "late.py", "late\n", "Late work"))
        self.assertIn("Late work", self.get(repo, "lost-commits").title)

    def test_partly_merged_branch_is_still_lost(self):
        repo = self.feature(("a.py", b"a\n"), ("b.py", b"b\n"))
        self.squash(repo, change=lambda: self.g(repo, "rm", "-q", "-f", "b.py"))
        self.assertIn("lost-commits", self.ids(repo))

    def test_nearly_equal_contents_are_still_lost(self):
        # same file names, but the bytes in main differ in a way that is easy to miss
        for what, mine, theirs in (("indentation", b"if x:\n    y\n", b"if x:\n  y\n"),
                                   ("latin-1 letters", b"caf\xe9\n", b"caf\xe8\n"),
                                   ("line endings", b"a\r\n", b"a\n"),
                                   ("binary", b"\0\1\2", b"\0\1\3")):
            with self.subTest(what):
                repo = self.feature(("a.py", b"a\n"), ("f.dat", mine))
                self.squash(repo, change=lambda: self.put(repo, "f.dat", theirs))
                self.assertIn("lost-commits", self.ids(repo))

    def test_same_edit_in_another_place_is_still_lost(self):
        # the same lines around it, so without line numbers both diffs look equal
        block = b"retry:\n  a: 1\n  b: 2\n  c: 3\n  on: false\n  d: 4\n  e: 5\n  f: 6\n"
        changed = block.replace(b"false", b"true")
        for what, top in (("other line", b""), ("same line number, main got a header", b"# top\n" * 8)):
            with self.subTest(what):
                repo = self.make("clean")
                self.put(repo, "f.yml", block * 3)
                self.g(repo, "commit", "-q", "-m", "Add f")
                self.g(repo, "switch", "-q", "-c", "feature")
                self.put(repo, "f.yml", block + changed.replace(b"true", b"yes") + block)
                self.g(repo, "commit", "-q", "-m", "Try yes")
                self.put(repo, "f.yml", block + changed + block)
                self.g(repo, "commit", "-q", "-m", "Retry the second")
                self.g(repo, "switch", "-q", "main")
                if top:
                    self.put(repo, "f.yml", top + block * 3)
                    self.g(repo, "commit", "-q", "-m", "Add a header")
                self.put(repo, "f.yml", top + changed + block * 2)
                self.g(repo, "commit", "-q", "-m", "Retry the first")
                sandbox.commit(repo, "z.py", "z\n", "Something later")
                self.g(repo, "branch", "-D", "feature")
                self.assertIn("lost-commits", self.ids(repo))

    @unittest.skipIf(os.name == "nt", "Windows does not allow these file names")
    def test_binary_and_strange_file_names_are_quiet_when_merged(self):
        repo = self.feature(("logo.png", b"\0\1\2"), ("a b\n\x1e;$(x).txt", b"x\n"), ("-n", b"y\n"),
                            ("caf\u00e9.txt", b"caf\xe9\n"))
        self.squash(repo)
        self.assertNotIn("lost-commits", self.ids(repo))


class EdgeCases(helpers.SandboxCase):
    def test_not_a_repo(self):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, d)
        with self.assertRaises(NotARepo):
            Repo(d)

    def cli(self, *args, **env):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return subprocess.run([sys.executable, "-m", "gitsos", *args], cwd=root, env=dict(os.environ, **env),
                              capture_output=True, text=True)

    def test_folder_that_does_not_exist(self):
        repo = self.make("clean")
        for path in (os.path.join(repo, "nope"), os.path.join(repo, "app.py")):
            p = self.cli(path)
            self.assertEqual(p.returncode, 2)
            self.assertIn("no such folder", p.stderr)
            self.assertNotIn("Traceback", p.stderr)

    def test_repository_of_another_user(self):
        # without the system and user settings: they can trust every folder, as on GitHub's Ubuntu machines
        with mock.patch.dict(git.ENV, GIT_TEST_ASSUME_DIFFERENT_OWNER="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull):
            with self.assertRaisesRegex(NotARepo, "safe.directory"):
                Repo(self.make("clean"))

    def test_output_that_cannot_show_a_name(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "\u4e2d\u6587")
        p = self.cli(repo, PYTHONIOENCODING="cp1252")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("branch \\u4e2d\\u6587", p.stdout)
        self.assertNotIn("?", p.stdout)  # git would read it as a wildcard in a file name

    @unittest.skipIf(os.name == "nt", "Windows does not allow this name")
    def test_folder_name_that_ends_with_a_space(self):
        repo = self.make("reset-hard")
        os.rename(repo, repo + " ")
        self.assertIn("lost-commits", self.ids(repo + " "))

    def test_partial_clone_downloads_nothing(self):
        repo = self.make("clean")
        for text in ("one\ntwo\n", "one\ntwo\nthree\n"):
            sandbox.commit(repo, "app.py", text, "Main " + text[-6:-1])
        self.g(repo, "push", "-q")
        origin = self.g(repo, "remote", "get-url", "origin")
        self.g(origin, "config", "uploadpack.allowFilter", "true")
        partial = os.path.join(self.dest, "partial")
        self.g(self.dest, "clone", "-q", "--filter=blob:none", pathlib.Path(origin).absolute().as_uri(), partial)
        self.g(partial, "switch", "-q", "--no-track", "-c", "topic", "origin/main~2")
        with mock.patch.dict(sandbox.IDENT, GIT_AUTHOR_DATE="2024-01-01T00:00:00"):
            sandbox.commit(partial, "app.py", "mine\n", "Mine")
        self.g(partial, "switch", "-q", "main")
        self.g(partial, "branch", "-q", "-D", "topic")
        packs = os.path.join(partial, ".git", "objects", "pack")
        before = sorted(os.listdir(packs))
        self.assertIn("lost-commits", self.ids(partial))
        self.assertEqual(sorted(os.listdir(packs)), before)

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
        with self.assertRaises(ValueError):
            run(".", "config", "user.name", "x")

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
