"""The promise of gitsos: every suggested command works when pasted as printed.

Each test builds a broken repository, runs the suggested commands for one option, and checks
with plain git that the problem is really gone and no work was lost.
"""
import os
import shlex
import shutil
import subprocess
import time
import unittest
from unittest import mock

import helpers
from gitsos import sandbox
from gitsos.model import HISTORY, LOSES, SAFE
from gitsos.render import render_text
from gitsos.repo import NotARepo, Repo


def read(path):
    with open(path) as f:
        return f.read()


class Fixes(helpers.SandboxCase):
    def test_rescue_after_reset_hard(self):
        repo = self.make("reset-hard")
        self.run_option(repo, self.get(repo, "lost-commits"), "rescue")
        branches = self.g(repo, "branch", "--list", "rescued-*")
        self.assertTrue(branches)
        name = branches.split()[-1]
        self.assertIn("Add filters", self.g(repo, "log", "--format=%s", name))
        self.assertIn("Add search", self.g(repo, "log", "--format=%s", name))
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_rescue_after_branch_delete(self):
        repo = self.make("deleted-branch")
        self.run_option(repo, self.get(repo, "lost-commits"), "rescue")
        name = self.g(repo, "branch", "--list", "rescued-*").split()[-1]
        self.assertEqual(self.g(repo, "log", "-1", "--format=%s", name), "Add refunds")

    def test_save_detached_work(self):
        repo = self.make("detached-work")
        self.run_option(repo, self.get(repo, "detached-head"), "save")
        self.assertEqual(self.g(repo, "branch", "--show-current"), "rescued-work")
        self.assertEqual(self.g(repo, "log", "-1", "--format=%s"), "Experiment with caching")
        self.assertNotIn("detached-head", self.ids(repo))

    def test_go_back_from_detached_head(self):
        repo = self.make("clean")
        self.g(repo, "checkout", "-q", "HEAD~1")
        self.run_option(repo, self.get(repo, "detached-head"), "back")
        self.assertEqual(self.g(repo, "branch", "--show-current"), "main")

    def test_move_commits_off_main(self):
        repo = self.make("wrong-branch")
        self.run_option(repo, self.get(repo, "commits-on-main"), "move")
        self.assertEqual(self.g(repo, "branch", "--show-current"), "my-feature")
        self.assertEqual(self.g(repo, "rev-parse", "main"), self.g(repo, "rev-parse", "origin/main"))
        self.assertEqual(self.g(repo, "rev-list", "--count", "origin/main..my-feature"), "2")

    def test_move_commits_keeps_uncommitted_edits(self):
        repo = self.make("wrong-branch")
        sandbox.write(repo, "app.py", "edited but not committed\n")
        self.run_option(repo, self.get(repo, "commits-on-main"), "move")
        self.assertEqual(read(os.path.join(repo, "app.py")), "edited but not committed\n")

    def test_abort_merge(self):
        repo = self.make("merge-conflict")
        self.run_option(repo, self.get(repo, "merge"), "abort")
        self.assertNotIn("merge", self.ids(repo))
        self.assertEqual(self.g(repo, "status", "--porcelain"), "")

    def test_modify_delete(self):
        for key, risk in (("keep", SAFE), ("delete", LOSES)):
            with self.subTest(key=key):
                repo = self.make("modify-delete")
                f = self.get(repo, "modify-delete")
                self.assertEqual(next(o.risk for o in f.options if o.key == key), risk)
                self.run_option(repo, f, key)
                self.assertEqual(self.g(repo, "ls-files", "-u"), "")
                self.assertEqual(os.path.exists(os.path.join(repo, "app.py")), key == "keep")
                if key == "keep":
                    self.assertEqual(self.g(repo, "show", ":app.py"), self.g(repo, "show", "feature:app.py"))
                self.run_option(repo, self.get(repo, "merge"), "finish")
                self.assertEqual(self.g(repo, "status", "--porcelain"), "")

    def test_modify_delete_alongside_a_text_conflict(self):
        repo = self.make("clean")
        name = "-John's notes.txt"
        self.g(repo, "mv", "--", "login.py", name)
        self.g(repo, "commit", "-m", "Rename")
        self.g(repo, "switch", "-c", "feature")
        sandbox.write(repo, name, "edited\n")
        sandbox.write(repo, "app.py", "feature\n")
        self.g(repo, "commit", "-am", "Edit both")
        self.g(repo, "switch", "main")
        self.g(repo, "rm", "--", name)
        sandbox.commit(repo, "app.py", "main\n", "Delete one and edit the other")
        sandbox.git(repo, "merge", "feature", check=False)
        sub = os.path.join(repo, "sub")
        os.mkdir(sub)
        merge = self.get(sub, "merge")
        self.assertIn("<<<<<<<", str(merge.options[0].steps))
        self.assertNotIn("notes.txt", str(merge.options[0].steps))
        self.run_option(sub, self.get(sub, "modify-delete"), "delete")
        self.assertEqual(self.g(repo, "diff", "--name-only", "--diff-filter=U"), "app.py")
        sandbox.write(repo, "app.py", "both\n")
        self.run_option(sub, merge, "finish")
        self.assertEqual(self.g(repo, "ls-files", "--", name), "")
        self.assertEqual(self.g(repo, "show", "HEAD:app.py"), "both")

    def test_renamed_to_two_different_names(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-c", "feature")
        self.g(repo, "mv", "app.py", "new.py")
        self.g(repo, "commit", "-m", "Rename on feature")
        self.g(repo, "switch", "main")
        self.g(repo, "mv", "app.py", "main.py")
        self.g(repo, "commit", "-m", "Rename on main")
        sandbox.git(repo, "merge", "feature", check=False)
        choices = {f.title: f for f in self.findings(repo) if f.id == "modify-delete"}
        self.assertIn("Only your branch", choices["Conflict in main.py"].why)
        self.assertIn("Only the incoming branch", choices["Conflict in new.py"].why)
        self.assertEqual([o.key for o in choices["Conflict in app.py"].options], ["delete"])
        for title, f in choices.items():
            self.run_option(repo, f, "keep" if title == "Conflict in new.py" else "delete")
        self.assertEqual(self.g(repo, "ls-files", "-u"), "")
        self.assertEqual(self.g(repo, "show", ":new.py"), self.g(repo, "show", "feature:new.py"))

    def test_finish_merge(self):
        repo = self.make("merge-conflict")
        sandbox.write(repo, "app.py", "def greet():\n    return 'both'\n")
        self.run_option(repo, self.get(repo, "merge"), "finish")
        self.assertNotIn("merge", self.ids(repo))
        self.assertEqual(len(self.g(repo, "log", "-1", "--format=%P").split()), 2)

    def test_abort_rebase_restores_branch(self):
        repo = self.make("rebase-conflict")
        self.run_option(repo, self.get(repo, "rebase"), "abort")
        self.assertEqual(self.g(repo, "branch", "--show-current"), "feature")
        self.assertEqual(self.g(repo, "log", "-1", "--format=%s"), "Change greeting on feature")
        self.assertNotIn("rebase", self.ids(repo))

    def test_continue_rebase(self):
        repo = self.make("rebase-conflict")
        sandbox.write(repo, "app.py", "def greet():\n    return 'resolved'\n")
        self.run_option(repo, self.get(repo, "rebase"), "continue")
        self.assertNotIn("rebase", self.ids(repo))
        self.assertEqual(self.g(repo, "branch", "--show-current"), "feature")

    def test_skip_in_rebase(self):
        repo = self.make("rebase-conflict")
        self.run_option(repo, self.get(repo, "rebase"), "skip")
        self.assertNotIn("rebase", self.ids(repo))

    def test_abort_cherry_pick(self):
        repo = self.make("cherry-pick-conflict")
        self.run_option(repo, self.get(repo, "cherry-pick"), "abort")
        self.assertNotIn("cherry-pick", self.ids(repo))

    def pick_two(self, op):
        """`git cherry-pick A B` or `git revert A B` that stopped on a conflict in the first commit."""
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "app.py", "feature\n", "Change app")
        sandbox.commit(repo, "more.py", "more\n", "Add more")
        if op == "cherry-pick":
            self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "app.py", "main\n", "Other change")
        first, second = ("feature~1", "feature") if op == "cherry-pick" else ("feature~2", "feature~1")
        self.assertNotEqual(sandbox.git(repo, op, "--no-edit", first, second, check=False).returncode, 0)
        return repo

    def test_finish_several_picks_after_a_commit(self):
        for op in ("cherry-pick", "revert"):
            with self.subTest(op):
                repo = self.pick_two(op)
                sandbox.write(repo, "app.py", "both\n")
                self.g(repo, "commit", "-q", "-a", "-m", "Resolved")
                self.assertIn("%s --continue" % op, self.g(repo, "status"))
                f = self.get(repo, op)
                self.assertEqual(f.severity, "stuck")
                self.run_option(repo, f, "finish")
                self.assertEqual(os.path.exists(os.path.join(repo, "more.py")), op == "cherry-pick")
                self.assertNotIn(op, self.ids(repo))

    def test_finish_when_nothing_is_left_to_commit(self):
        for op in ("cherry-pick", "revert"):
            with self.subTest(op):
                repo = self.pick_two(op)
                self.g(repo, "checkout", "HEAD", "--", "app.py")
                sandbox.write(repo, "login.py", "my edit\n")
                self.run_option(repo, self.get(repo, op), "finish")
                self.assertEqual(read(os.path.join(repo, "login.py")), "my edit\n")
                self.assertEqual(os.path.exists(os.path.join(repo, "more.py")), op == "cherry-pick")
                self.assertNotIn(op, self.ids(repo))

    def test_a_pick_that_git_never_tried_is_named(self):
        for op in ("cherry-pick", "revert"):
            with self.subTest(op):
                repo = self.make("clean")
                self.g(repo, "switch", "-q", "-c", "feature")
                for name in ("one.py", "two.py", "three.py"):
                    sandbox.commit(repo, name, "x\n", "Add " + name)
                if op == "cherry-pick":
                    self.g(repo, "switch", "-q", "main")
                sha, start = self.g(repo, "rev-parse", "--short", "feature~1"), self.g(repo, "rev-parse", "feature~3")
                sandbox.write(repo, "two.py", "my edit\n")  # in the way, so git stops before the second commit
                sandbox.git(repo, op, "--no-edit", "feature~2", "feature~1", "feature", check=False)
                f = self.get(repo, op)
                self.assertIn(sha + " 'Add two.py'", f.why)
                self.assertIn("1 other still to do", f.why)
                hint = next(s.note for s in f.options[0].steps if s.cmd is None)
                self.assertIn("`git %s %s`" % (op, sha), hint)
                self.g(repo, "stash", "-q", "-u")
                self.g(repo, *(["-c", "core.editor=true"] + hint.split("`")[1].split()[1:]))
                self.run_option(repo, f, "finish")
                self.assertEqual(self.g(repo, "rev-list", "--count", start + "..HEAD"), "3" if op == "cherry-pick" else "6")
                self.assertNotIn(op, self.ids(repo))

    def test_go_on_while_something_is_staged(self):
        repo = self.pick_two("cherry-pick")
        sandbox.write(repo, "app.py", "both\n")
        self.g(repo, "commit", "-q", "-a", "-m", "Resolved")
        sandbox.write(repo, "new.py", "new\n")
        self.g(repo, "add", "new.py")
        steps = [s.cmd for s in self.get(repo, "cherry-pick").options[0].steps if s.cmd]
        self.assertEqual(steps, ["git commit", "git cherry-pick --continue"])  # alone, git refuses the second one
        self.g(repo, "commit", "-q", "-m", "Mine")
        self.g(repo, *steps[1].split()[1:])
        self.assertTrue(os.path.exists(os.path.join(repo, "more.py")))

    def test_undo_a_merge_warns_about_an_ignored_file(self):
        repo = self.make("clean")
        sandbox.commit(repo, "conf", "old\n", "Add conf")
        self.g(repo, "switch", "-q", "-c", "feature")
        self.g(repo, "rm", "-q", "conf")
        sandbox.commit(repo, ".gitignore", "conf\n", "Ignore conf")
        self.g(repo, "switch", "-q", "main")
        self.g(repo, "merge", "-q", "--no-ff", "--no-edit", "feature")
        self.assertEqual(self.get(repo, "last-action").options[0].risk, "rewrites history")
        sandbox.write(repo, "conf", "my password\n")
        o = self.get(repo, "last-action").options[0]
        self.assertEqual(o.risk, "can lose uncommitted work")
        self.assertIn("1 file in your folder can be overwritten", o.steps[0].note)
        self.run_option(repo, self.get(repo, "last-action"), o.key)
        self.assertEqual(read(os.path.join(repo, "conf")), "old\n")

    def ignored_file(self, repo):
        """main ignores .env; branch "team" has a file with that name. Leaves you on main, with your own .env."""
        sandbox.commit(repo, ".gitignore", ".env\n", "Ignore .env")
        self.g(repo, "switch", "-q", "-c", "team")
        sandbox.write(repo, ".env", "TEAM\n")
        self.g(repo, "add", "-f", ".env")
        self.g(repo, "commit", "-q", "-m", "Add a shared .env")
        self.g(repo, "switch", "-q", "main")
        sandbox.write(repo, ".env", "MY SECRET\n")

    def check_switch(self, repo, fid, key):
        env = os.path.join(repo, ".env")
        o = next(o for o in self.get(repo, fid).options if o.key == key)
        self.assertIn(".env", o.steps[0].note)
        with self.assertRaises(AssertionError):  # git refuses while the file is there
            self.run_option(repo, self.get(repo, fid), key)
        self.assertEqual(read(env), "MY SECRET\n")
        os.rename(env, env + ".mine")
        self.run_option(repo, self.get(repo, fid), key)
        self.assertEqual((read(env), read(env + ".mine")), ("TEAM\n", "MY SECRET\n"))

    def test_switch_back_does_not_overwrite_an_ignored_file(self):
        repo = self.make("clean")
        self.ignored_file(repo)
        self.check_switch(repo, "last-action", "back")

    def test_leaving_a_detached_head_does_not_overwrite_an_ignored_file(self):
        repo = self.make("clean")
        self.ignored_file(repo)
        os.remove(os.path.join(repo, ".env"))
        self.g(repo, "switch", "-q", "team")
        self.g(repo, "switch", "-q", "--detach", "main")
        sandbox.write(repo, ".env", "MY SECRET\n")
        self.check_switch(repo, "detached-head", "back")

    def test_other_commands_that_overwrite_an_ignored_file_say_so(self):
        """These have no option to stop, so the label must not be [safe] and the file must be named."""
        def bisect(repo):
            self.ignored_file(repo)
            os.remove(os.path.join(repo, ".env"))
            self.g(repo, "switch", "-q", "team")
            self.g(repo, "bisect", "start", "HEAD", "HEAD~2")

        def pull(repo):
            self.ignored_file(repo)
            self.g(repo, "push", "-q", "origin", "team:main")

        def diverged(repo):
            pull(repo)
            sandbox.commit(repo, "new.py", "x = 1\n", "Work of my own")

        def stash(repo):
            sandbox.write(repo, ".env", "TEAM\n")
            self.g(repo, "add", ".env")
            self.g(repo, "stash")
            self.g(repo, "stash", "drop")
            sandbox.commit(repo, ".gitignore", ".env\n", "Ignore .env")

        def reset(repo):
            self.ignored_file(repo)
            self.g(repo, "merge", "-q", "team")
            self.g(repo, "branch", "-D", "team")
            self.g(repo, "reset", "-q", "--hard", "HEAD~1")

        for setup, fid, key in ((bisect, "bisect", "reset"), (pull, "behind", "pull"), (diverged, "diverged", "merge"),
                                (diverged, "diverged", "rebase"), (stash, "dropped-stash", "apply"),
                                (reset, "lost-commits", "reset-to")):
            with self.subTest(fid, key=key):
                repo = self.make("clean")
                setup(repo)
                if os.path.exists(os.path.join(repo, ".env")):
                    os.remove(os.path.join(repo, ".env"))
                quiet = next(o for o in self.get(repo, fid, deep=True).options if o.key == key)
                self.assertEqual(quiet.risk == LOSES, key == "reset-to")  # that one always has the label
                self.assertTrue(quiet.steps[0].cmd)
                sandbox.write(repo, ".env", "MY SECRET\n")
                f = self.get(repo, fid, deep=True)
                o = next(o for o in f.options if o.key == key)
                self.assertEqual(o.risk, LOSES)
                self.assertIn(".env", o.steps[0].note)
                self.run_option(repo, f, key)
                self.assertEqual(read(os.path.join(repo, ".env")), "TEAM\n")  # so the warning is true

    def test_a_branch_name_from_a_file_is_not_an_option(self):
        repo = self.make("bisect")
        with open(os.path.join(repo, ".git", "BISECT_START"), "w") as f:
            f.write("--output=written")
        self.get(repo, "bisect")
        self.assertFalse(os.path.exists(os.path.join(repo, "written")))

    def test_resolve_a_squash_conflict(self):
        repo = self.make("squash-conflict")
        sandbox.write(repo, "app.py", "def greet():\n    return 'both'\n")
        self.run_option(repo, self.get(repo, "unresolved"), "resolve")
        self.assertNotIn("unresolved", self.ids(repo))
        self.g(repo, "commit", "-q", "-m", "Squash")
        self.assertEqual(self.g(repo, "ls-files"), "app.py\nlogin.py\nnav.py\ntest_app.py")

    def test_give_up_a_squash_conflict(self):
        repo = self.make("squash-conflict")
        sandbox.write(repo, "login.py", "edited\n")
        sandbox.write(repo, "new.txt", "mine\n")
        self.run_option(repo, self.get(repo, "unresolved"), "undo")
        self.assertEqual(self.g(repo, "status", "--porcelain"), "M login.py\n?? new.txt")
        self.assertEqual(read(os.path.join(repo, "login.py")), "edited\n")

    def test_a_picture_has_no_conflict_lines(self):
        """`git add` alone would keep one version, and dropping the stash then throws the other one away."""
        repo = self.make("clean")
        logo = os.path.join(repo, "logo.png")
        for data, cmd in ((b"\0old", "commit"), (b"\0mine", "stash"), (b"\0team", "commit")):
            with open(logo, "wb") as f:
                f.write(data)
            self.g(repo, "add", "logo.png")
            self.g(repo, *((cmd,) if cmd == "stash" else (cmd, "-q", "-m", "Logo")))
        sandbox.git(repo, "stash", "pop", check=False)
        o = next(o for o in self.get(repo, "stash-conflict").options if o.key == "resolve")
        self.assertIn("no such lines in logo.png", o.steps[1].note)
        self.g(repo, "checkout", "--theirs", "--", "logo.png")  # as the note says
        self.run_option(repo, self.get(repo, "stash-conflict"), "resolve")
        with open(logo, "rb") as f:
            self.assertEqual(f.read(), b"\0mine")
        for name in ("stash-conflict", "merge-conflict", "rebase-conflict"):
            f = self.findings(self.make(name))[0]
            self.assertNotIn("no such lines", "".join(s.note for o in f.options for s in o.steps))

    def pushed_work(self):
        """A branch with two commits that you pushed yourself."""
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "search")
        sandbox.commit(repo, "search.py", "RESULTS = []\n", "Start search")
        sandbox.commit(repo, "key.txt", "secret\n", "Add key by accident")
        self.g(repo, "push", "-q", "-u", "origin", "search")
        return repo

    def test_squash_after_push(self):
        repo = self.pushed_work()
        self.g(repo, "reset", "-q", "--soft", "HEAD~2")
        self.g(repo, "commit", "-q", "-m", "Search feature")
        f = self.get(repo, "diverged")
        self.assertIn("You pushed 'Add key by accident', 'Start search' yourself", f.why)
        self.run_option(repo, f, "force")
        self.assertEqual(self.g(repo, "log", "--format=%s", "origin/main..origin/search"), "Search feature")

    def test_removed_commit_does_not_hide_work_of_others(self):
        repo = self.pushed_work()
        mate = sandbox.other_clone(self.dest, os.path.join(self.dest, "origin.git"))
        self.g(mate, "switch", "-q", "search")
        with mock.patch.dict(sandbox.IDENT, GIT_AUTHOR_EMAIL="mate@example.com", GIT_COMMITTER_EMAIL="mate@example.com"):
            sandbox.commit(mate, "docs.md", "# docs\n", "Add docs")
        for pushed_by_me in (False, True):
            with self.subTest(pushed_by_me):
                self.g(mate, "push", "-q")
                if pushed_by_me:  # their commit was in what you pushed
                    self.g(repo, "reset", "-q", "--hard", "origin/search")
                    sandbox.commit(repo, "more.py", "x = 1\n", "More")
                    self.g(repo, "push", "-q")
                    self.g(repo, "reset", "-q", "--hard", "HEAD~3")
                else:
                    self.g(repo, "reset", "-q", "--hard", "HEAD~1")
                sandbox.commit(repo, "x.py", "x = 1\n", "Something else")
                self.g(repo, "fetch", "-q")
                self.assertEqual([o.key for o in self.get(repo, "diverged").options], ["rebase", "merge"])

    def test_never_offers_to_overwrite_main_from_a_feature_branch(self):
        for main in ("main", "develop"):
            with self.subTest(main):
                repo = self.make("clean")
                if main == "develop":  # what `git clone` notes down when the server's default branch has another name
                    self.g(repo, "push", "-q", "origin", "main:develop")
                    self.g(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop")
                self.g(repo, "switch", "-q", "-c", "fix", "origin/" + main)
                self.g(repo, "commit", "-q", "--amend", "-m", "Add better tests")
                before = self.g(repo, "rev-parse", "origin/" + main)
                self.g(repo, "config", "push.default", "upstream" if main == "main" else "simple")
                f = self.get(repo, "rewritten-after-push")
                self.assertEqual([o.key for o in f.options], ["own-branch", "server"])
                self.run_option(repo, f, "own-branch")
                self.assertEqual(self.g(repo, "rev-parse", "origin/" + main), before)
                self.assertEqual(self.g(repo, "rev-parse", "origin/fix"), self.g(repo, "rev-parse", "HEAD"))

    def test_going_back_to_the_server_names_newer_commits(self):
        repo = self.make("rewritten-after-push")
        self.assertNotIn("off your branch", self.get(repo, "rewritten-after-push").options[1].steps[-1].note)
        sandbox.commit(repo, "x.py", "x = 1\n", "Something new")
        self.assertIn("takes 1 commit off your branch", self.get(repo, "rewritten-after-push").options[1].steps[-1].note)

    def test_pushed_without_upstream(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "nav")
        self.assertEqual(self.ids(repo)[0], "no-upstream")
        self.assertIn("not on origin yet", self.get(repo, "no-upstream").title)
        sandbox.commit(repo, "nav.py", "NAV = []\n", "Add navbar")
        self.assertIn("(not pushed anywhere yet)", render_text(Repo(repo), []))
        self.assertIn("last-action", self.ids(repo))
        self.g(repo, "push", "-q", "origin", "nav")
        self.assertIn("(all its commits are on the server)", render_text(Repo(repo), []))
        self.assertEqual(self.ids(repo), ["no-upstream"])  # and no "undo the commit", as after any push
        self.run_option(repo, self.get(repo, "no-upstream"), "link")
        self.assertEqual(self.g(repo, "rev-parse", "--abbrev-ref", "@{u}"), "origin/nav")
        self.assertEqual(self.ids(repo), [])

    def test_undo_says_when_it_is_on_the_server_already(self):
        repo = self.make("amended")
        self.assertNotIn("git revert", str(self.get(repo, "last-action")))
        self.g(repo, "push", "-q", "--force", "origin", "HEAD:refs/heads/other")  # `git push` does not go there
        self.assertNotIn("git revert", str(self.get(repo, "last-action")))
        self.g(repo, "push", "-q", "--force", "origin", "HEAD")
        self.assertIn("git revert", self.get(repo, "last-action").options[0].steps[-1].note)

    def test_undo_says_when_the_branch_has_another_name_on_the_server(self):
        repo = self.make("amended")
        self.g(repo, "switch", "-qc", "fix")
        self.g(repo, "commit", "-q", "--amend", "-m", "Fix")
        self.g(repo, "push", "-q", "-u", "origin", "fix:bob/fix")
        self.assertIn("git revert", self.get(repo, "last-action").options[0].steps[-1].note)

    def test_undo_of_a_rebase_that_only_took_over_new_commits(self):
        """HEAD is a commit of the server then, but this branch is not on the server."""
        repo = self.make("behind")
        self.g(repo, "switch", "-qc", "topic")
        self.g(repo, "fetch", "-q")
        self.g(repo, "rebase", "-q", "origin/main")
        self.assertNotIn("on the server already", str(self.get(repo, "last-action")))

    def test_rebase_on_a_detached_head_offers_no_undo(self):
        """The entry before is not where HEAD was before the rebase."""
        repo = self.make("diverged")
        self.g(repo, "switch", "-q", "--detach")
        sandbox.commit(repo, "x.py", "x = 1\n", "Second")
        self.g(repo, "pull", "-q", "--rebase", "origin", "main")
        self.assertNotIn("last-action", self.ids(repo))

    def test_lost_commit_behind_a_long_rebase(self):
        repo = self.make("reset-hard")
        with open(os.path.join(repo, ".git", "logs", "HEAD"), "a", newline="\n") as f:
            head = self.g(repo, "rev-parse", "HEAD")
            f.write("%s %s A <a@b.c> %d +0000\trebase (pick): x\n" % (head, head, time.time()) * 1000)
        self.assertIn("lost-commits", self.ids(repo))

    def test_several_squash_merged_branches_from_one_place(self):
        repo = self.make("clean")
        for n in range(4):
            self.g(repo, "switch", "-qc", "b%d" % n, "HEAD" if n == 0 else "main~%d" % n)
            for part in ("a", "b"):
                sandbox.commit(repo, "%d%s.py" % (n, part), "x\n", "Part %s of %d" % (part, n))
            self.g(repo, "switch", "-q", "main")
            if n == 2:
                sandbox.commit(repo, "other.py", "x\n", "Not merged")
            else:
                self.g(repo, "merge", "-q", "--squash", "b%d" % n)
                self.g(repo, "commit", "-qm", "Squash %d" % n)
            self.g(repo, "branch", "-qD", "b%d" % n)
        for n in range(4):
            sandbox.commit(repo, "%da.py" % n, "edited\n", "Edit %d" % n)
        self.assertEqual([t["subject"] for t in Repo(repo).lost_tips()], ["Part b of 2"])

    def test_damaged_repositories(self):
        def cut(name):
            return lambda repo: sandbox.write(repo, name, "")

        def remove(name):
            sha = [None]

            def f(repo):
                sha[0] = self.g(repo, "rev-parse", name)
                path = os.path.join(repo, ".git", "objects", sha[0][:2], sha[0][2:])
                os.chmod(path, 0o666)  # Windows does not delete a read-only file
                os.remove(path)
            return f

        for name, damage, option, state in (
                ("empty branch file", cut(".git/refs/heads/main"), "ref", ""),
                ("another branch", cut(".git/refs/heads/other"), "ref", ""),
                ("index", lambda repo: sandbox.write(repo, ".git/index", "garbage"), "index", ""),
                ("last commit", remove("HEAD"), "ref", "A  test_app.py"),
                ("tree", remove("HEAD^{tree}"), "", None)):
            with self.subTest(name):
                repo = self.make("clean")
                sandbox.commit(repo, "test_app.py", "x\n", "Local")
                self.g(repo, "rm", "-q", "test_app.py")
                self.g(repo, "commit", "-qm", "Remove")
                self.g(repo, "revert", "--no-edit", "HEAD")
                self.g(repo, "branch", "other")
                damage(repo)
                found = self.findings(repo)
                self.assertEqual([f.id for f in found], ["unreadable"])
                text = render_text(Repo(repo), found)
                for guess in ("No commits yet", "not on the server", "backup-before-sos", "working folder: clean"):
                    self.assertNotIn(guess, text)
                if option:
                    self.run_option(repo, found[0], option)
                    if name == "last commit":  # that branch was at this commit too, and never at another one
                        os.remove(os.path.join(repo, ".git", "refs", "heads", "other"))
                    self.assertNotIn("unreadable", self.ids(repo))
                    self.assertEqual(self.g(repo, "status", "--porcelain").replace(" M", "A "), state)

    @unittest.skipIf(os.name == "nt", "Remove-Item with an odd path is a case for test_quoting")
    def test_damaged_branch_of_a_worktree_below_an_odd_folder(self):
        self.make("clean")
        odd = os.path.join(self.dest, "w[1]*")
        os.mkdir(odd)
        repo, tree = os.path.join(odd, "p"), os.path.join(self.dest, "tree")
        os.rename(os.path.join(self.dest, "myproject"), repo)
        self.g(repo, "worktree", "add", "-q", "-b", "wt", tree)
        sandbox.write(repo, ".git/refs/heads/wt", "")
        self.run_option(tree, self.get(tree, "unreadable"), "ref")
        self.assertNotIn("unreadable", self.ids(tree))

    def test_diverged_with_edits_and_other_settings(self):
        for setting in ("", "merge.ff=only", "pull.ff=only"):
            for staged in (False, True):
                for option in ("rebase", "merge"):
                    with self.subTest(setting, staged=staged, option=option):
                        repo = self.make("diverged")
                        if setting:
                            self.g(repo, "config", *setting.split("="))
                        name = self.g(repo, "ls-files").split("\n")[0]
                        sandbox.write(repo, name, read(os.path.join(repo, name)) + "# edit\n")
                        if staged:
                            self.g(repo, "add", name)
                        self.run_option(repo, self.get(repo, "diverged"), option)
                        if staged:
                            self.g(repo, "stash", "pop", "-q", "--index")
                        self.assertIn("# edit", read(os.path.join(repo, name)))
                        self.assertNotIn("diverged", self.ids(repo))

    def test_pull_keeps_a_staged_version_that_was_edited_again(self):
        for option in ("rebase", "merge"):
            with self.subTest(option):
                repo = self.make("diverged")
                name = self.g(repo, "ls-files").split("\n")[0]
                old = read(os.path.join(repo, name))
                sandbox.write(repo, name, old + "# staged\n")
                self.g(repo, "add", name)
                sandbox.write(repo, name, old + "# in the folder\n")
                f = self.get(repo, "diverged")
                self.assertTrue(all("`git stash pop --index`" in o.steps[0].note for o in f.options[:2]))
                self.run_option(repo, f, option)
                self.g(repo, "stash", "pop", "-q", "--index")
                self.assertIn("# staged", self.g(repo, "show", ":" + name))
                self.assertIn("# in the folder", read(os.path.join(repo, name)))

    def test_pull_after_rm_cached_add_n_and_chmod(self):
        for option in ("rebase", "merge"):
            for change in (["rm", "-q", "--cached", "%s"], ["add", "-N", "new"], ["update-index", "--chmod=+x", "%s"]):
                with self.subTest(option=option, change=change):
                    repo = self.make("diverged")
                    self.g(repo, "config", "core.fileMode", "false")
                    name = self.g(repo, "ls-files").split("\n")[0]
                    sandbox.write(repo, "new", "NEW\n")
                    self.g(repo, *[c.replace("%s", name) for c in change])
                    before = self.g(repo, "ls-files", "-s", "--", name)
                    self.run_option(repo, self.get(repo, "diverged"), option)
                    self.assertNotIn("rebase", self.ids(repo))
                    self.g(repo, "stash", "pop", "-q", "--index")
                    self.assertEqual(self.g(repo, "ls-files", "-s", "--", name), before)
                    self.assertEqual(read(os.path.join(repo, "new")), "NEW\n")

    def test_rebase_says_that_it_leaves_out_merge_commits(self):
        repo = self.make("diverged")
        self.assertNotIn("merge commit", self.get(repo, "diverged").options[0].steps[-1].note)
        self.g(repo, "switch", "-qc", "topic")
        sandbox.commit(repo, "topic.py", "x\n", "Topic")
        self.g(repo, "switch", "-q", "main")
        self.g(repo, "merge", "-q", "--no-ff", "--no-edit", "topic")
        self.assertIn("leaves out your merge commit,", self.get(repo, "diverged").options[0].steps[-1].note)

    def test_main_that_follows_a_branch_here_is_not_unpushed(self):
        repo = self.make("wrong-branch")
        self.assertIn("commits-on-main", self.ids(repo))
        self.g(repo, "branch", "-q", "base", "main~2")
        self.g(repo, "branch", "-q", "--set-upstream-to=base")
        self.assertNotIn("commits-on-main", self.ids(repo))

    def test_pull_with_a_folder_where_a_file_was(self):
        repo = self.make("diverged")
        name = self.g(repo, "ls-files").split("\n")[0]
        os.remove(os.path.join(repo, name))
        os.mkdir(os.path.join(repo, name))
        sandbox.write(repo, name + "/x", "DEEP\n")
        for o in self.get(repo, "diverged").options:
            self.assertEqual(o.risk, "can lose uncommitted work")
            self.assertIn(name, o.steps[0].note)

    def test_fast_forward_with_rebase_settings_keeps_the_staged_version(self):
        repo = self.make("behind")
        self.g(repo, "config", "pull.rebase", "true")
        self.g(repo, "config", "rebase.autoStash", "true")
        name = self.g(repo, "ls-files").split("\n")[0]
        old = read(os.path.join(repo, name))
        sandbox.write(repo, name, old + "# staged\n")
        self.g(repo, "add", name)
        sandbox.write(repo, name, old + "# in the folder\n")
        step = self.get(repo, "behind").options[0].steps[-1].cmd
        subprocess.run(step, shell=True, cwd=repo, capture_output=True)  # git may refuse, but it must not lose anything
        self.assertIn("# staged", self.g(repo, "show", ":" + name))

    def test_rebase_that_could_not_start(self):
        repo = self.make("diverged")
        name = self.g(repo, "ls-files").split("\n")[0]
        self.g(repo, "rm", "-q", "--cached", name)
        p = subprocess.run(["git", "pull", "-q", "--rebase", "--autostash"], cwd=repo, capture_output=True)
        self.assertNotEqual(p.returncode, 0)
        if os.path.exists(os.path.join(repo, ".git/rebase-merge")):  # since some version, git cleans up
            self.run_option(repo, self.get(repo, "rebase"), "quit")
            self.assertNotIn("rebase", self.ids(repo))
        self.assertTrue(os.path.exists(os.path.join(repo, name)))

    def test_edits_in_other_files_during_a_rebase_conflict(self):
        repo = self.make("rebase-conflict")
        self.assertNotIn("other files", str(self.get(repo, "rebase").options[0]))
        name = next(n for n in self.g(repo, "ls-files").split("\n") if n not in self.g(repo, "diff", "--name-only", "--diff-filter=U"))
        sandbox.write(repo, name, "edited\n")
        self.assertIn("other files", str(self.get(repo, "rebase").options[0]))

    def test_give_up_with_a_file_added_without_content(self):
        for scenario, op in (("merge-conflict", "merge"), ("cherry-pick-conflict", "cherry-pick")):
            with self.subTest(op):
                repo = self.make(scenario)
                sandbox.write(repo, "new", "NEW\n")
                self.g(repo, "add", "-N", "new")
                self.run_option(repo, self.get(repo, op), "abort")
                self.assertNotIn(op, self.ids(repo))
                self.assertEqual(read(os.path.join(repo, "new")), "NEW\n")

    def test_a_copy_hides_a_lost_commit_only_when_nothing_is_missing_in_it(self):
        clock = [time.time() - 5000]

        def run(repo, *args, todo=None, **kw):
            clock[0] += 60
            env = {"GIT_%s_DATE" % who: "%d +0000" % clock[0] for who in ("AUTHOR", "COMMITTER")}
            with mock.patch.dict(sandbox.IDENT, GIT_SEQUENCE_EDITOR="sed -i.bak %s" % todo if todo else "true", GIT_EDITOR="true", **env):
                sandbox.git(repo, *args, **kw)

        def commit(repo, name, text, subject, *more):
            sandbox.write(repo, name, text)
            run(repo, "add", name)
            run(repo, "commit", "-qm", subject, *more)

        def squash_and_drop(repo):
            run(repo, "branch", "backup")
            commit(repo, "c.py", "c\n", "Part c")
            run(repo, "rebase", "-q", "-i", "main", todo="-e '2s/^pick/squash/' -e '/Part c/d'")
            return ["Part c"]

        def work_in_a_pushed_commit(repo):
            run(repo, "push", "-q", "origin", "work")
            commit(repo, "a.py", "a\nmuch more\n", "fixup! Part a")
            run(repo, "rebase", "-q", "-i", "--autosquash", "main")
            run(repo, "switch", "-q", "main")
            run(repo, "branch", "-qD", "work")
            return ["Part b"]

        def amend_a_pushed_commit(repo):
            run(repo, "push", "-q", "origin", "work")
            commit(repo, "b.py", "b\nmuch more\n", "Part b", "--amend")
            run(repo, "switch", "-q", "main")
            run(repo, "branch", "-qD", "work")
            return ["Part b"]

        def picked_by_hand(repo):
            run(repo, "switch", "-q", "main")
            commit(repo, "b.py", "old\n", "Old b")
            run(repo, "cherry-pick", "work", check=False)
            sandbox.write(repo, "b.py", "old\nmade to fit\n")
            run(repo, "add", "b.py")
            run(repo, "commit", "-q", "--no-edit")
            run(repo, "reset", "-q", "--hard", "HEAD~1")
            return ["Part b"]

        def rebase_undone(repo):
            run(repo, "switch", "-q", "main")
            commit(repo, "m.py", "m\n", "On main")
            run(repo, "switch", "-q", "work")
            run(repo, "rebase", "-q", "main")
            run(repo, "reset", "-q", "--hard", "ORIG_HEAD")
            return []

        def picked_and_undone(repo):
            run(repo, "switch", "-q", "main")
            run(repo, "cherry-pick", "work~1", "work")
            run(repo, "reset", "-q", "--hard", "HEAD~2")
            return []

        for case in (squash_and_drop, work_in_a_pushed_commit, amend_a_pushed_commit, picked_by_hand, rebase_undone, picked_and_undone):
            with self.subTest(case.__name__):
                repo = self.make("clean")
                run(repo, "switch", "-q", "-c", "work")
                commit(repo, "a.py", "a\n", "Part a")
                commit(repo, "b.py", "b\n", "Part b")
                self.assertEqual(case(repo), [t["subject"] for t in Repo(repo).lost_tips()])

    def test_no_shared_commit_with_edits_settings_and_an_ignored_file(self):
        repo = self.make("clean")
        self.ignored_file(repo)
        os.remove(os.path.join(repo, ".env"))
        self.g(repo, "push", "-q", "origin", "team:main")
        self.g(repo, "switch", "-q", "--orphan", "new")
        sandbox.commit(repo, "mine.py", "x\n", "Mine")
        sandbox.write(repo, ".git/info/exclude", ".env\n")
        self.g(repo, "branch", "-q", "--set-upstream-to=origin/main")
        self.g(repo, "config", "merge.ff", "only")
        sandbox.write(repo, "mine.py", "y\n")
        self.g(repo, "add", "mine.py")
        sandbox.write(repo, ".env", "MY SECRET\n")
        o = self.get(repo, "diverged").options[0]
        self.assertIn("lose", o.risk)
        self.assertIn(".env", o.steps[0].note)
        os.remove(os.path.join(repo, ".env"))
        self.run_option(repo, self.get(repo, "diverged"), "merge")
        self.g(repo, "stash", "pop", "-q", "--index")
        self.assertNotIn("diverged", self.ids(repo))

    def test_an_ignored_file_where_git_needs_a_folder(self):
        for kind in ("file", "link"):
            with self.subTest(kind):
                repo = self.make("clean")
                sandbox.commit(repo, ".gitignore", "conf\n", "Ignore conf")
                self.g(repo, "switch", "-qc", "team")
                os.mkdir(os.path.join(repo, "conf"))
                sandbox.write(repo, "conf/app", "TEAM\n")
                self.g(repo, "add", "-f", "conf/app")
                self.g(repo, "commit", "-qm", "Add conf")
                self.g(repo, "switch", "-q", "main")
                path = os.path.join(repo, "conf")
                sandbox.write(repo, "conf", "MY SECRET\n") if kind == "file" else helpers.symlink("elsewhere", path)
                note = next(o for o in self.get(repo, "last-action").options if o.key == "back").steps[0].note
                self.assertIn("conf", note)
                self.assertTrue(os.path.lexists(path) and not os.path.isdir(path))

    def test_a_folder_of_ignored_files_where_git_needs_a_file(self):
        repo = self.make("clean")
        sandbox.commit(repo, ".gitignore", "*.env\n", "Ignore keys")
        self.g(repo, "switch", "-qc", "team")
        sandbox.commit(repo, "conf", "TEAM\n", "Add conf")
        self.g(repo, "switch", "-q", "main")
        os.mkdir(os.path.join(repo, "conf"))
        sandbox.write(repo, "conf/a.env", "MY SECRET\n")
        self.assertIn("conf", next(o for o in self.get(repo, "last-action").options if o.key == "back").steps[0].note)

    def test_undo_warns_about_an_ignored_file_where_a_folder_was(self):
        repo = self.make("clean")
        os.mkdir(os.path.join(repo, "d"))
        sandbox.commit(repo, "d/app", "x\n", "Add d")
        self.g(repo, "switch", "-qc", "team")
        self.g(repo, "rm", "-q", "d/app")
        sandbox.commit(repo, ".gitignore", "d\n", "Ignore d")
        self.g(repo, "switch", "-q", "main")
        self.g(repo, "merge", "-q", "team")
        sandbox.write(repo, "d", "MY SECRET\n")
        self.assertIn("1 file", str(self.get(repo, "last-action").options[0]))

    def test_rebase_over_a_file_that_was_committed_once(self):
        repo = self.make("diverged")
        sandbox.commit(repo, "x.env", "1\n", "Oops")
        self.g(repo, "rm", "-q", "--cached", "x.env")
        sandbox.commit(repo, ".gitignore", "*.env\n", "Untrack")
        sandbox.write(repo, "x.env", "MY SECRET\n")
        self.g(repo, "fetch", "-q")
        rebase, merge = self.get(repo, "diverged").options[:2]
        self.assertIn("x.env", rebase.steps[0].note)
        self.assertEqual((rebase.risk, merge.risk), ("can lose uncommitted work", "safe"))
        self.assertIn("after your last `git fetch`", merge.steps[-1].note)

    def test_no_shared_commit(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "--orphan", "new")
        sandbox.commit(repo, "mine.py", "x\n", "Mine")
        self.g(repo, "branch", "-q", "--set-upstream-to=origin/main")
        f = self.get(repo, "diverged")
        self.assertIn("nothing in common", f.title)
        self.run_option(repo, f, "merge")
        self.assertNotIn("diverged", self.ids(repo))

    def test_shallow_clone(self):
        repo = self.make("diverged")
        self.g(repo, "fetch", "-q")
        # what `git fetch --depth 1` leaves behind
        sandbox.write(repo, ".git/shallow", "".join(self.g(repo, "rev-parse", n) + "\n" for n in ("@{u}", self.g(repo, "merge-base", "@{u}", "HEAD"))))
        f = self.get(repo, "diverged")
        self.assertIn("too short", f.title)
        self.run_option(repo, f, "deepen")
        self.assertIn("both moved on", self.get(repo, "diverged").title)

    def with_submodule(self):
        lib, repo = self.make("clean"), self.make("clean")
        self.g(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", lib, "lib")
        self.g(repo, "commit", "-qm", "Add lib")
        return repo, os.path.join(repo, "lib")

    def test_detached_head_in_a_submodule_is_normal(self):
        repo, lib = self.with_submodule()
        self.g(lib, "switch", "-q", "--detach")
        f = self.get(lib, "detached-head")
        self.assertIn("normal", f.why)
        self.assertEqual([o.key for o in f.options], ["branch"])

    def test_conflict_about_the_commit_of_a_submodule(self):
        repo, lib = self.with_submodule()
        ids = []
        for branch in ("theirs", "main"):
            self.g(repo, "switch", "-q", *(["-c", branch] if branch != "main" else [branch]))
            self.g(lib, "switch", "-q", "--detach", "main")
            sandbox.commit(lib, "%s.py" % branch, "x\n", branch)
            ids.append(self.g(lib, "rev-parse", "HEAD"))
            self.g(repo, "commit", "-qam", branch)
        sandbox.git(repo, "merge", "theirs", check=False)
        f = self.get(repo, "merge")
        first = f.options[0].steps[0].note
        self.assertIn("%s and the other side %s" % (ids[1][:12], ids[0][:12]), first)
        self.assertNotIn("<<<<", str(f.options))
        self.g(lib, "merge", "-q", "--no-edit", ids[0])
        self.run_option(repo, f, "finish")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD:lib"), self.g(lib, "rev-parse", "HEAD"))

    def test_branch_that_is_open_in_another_worktree(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-qc", "feat")
        self.g(repo, "switch", "-q", "--detach")
        there = os.path.join(self.dest, "there")
        self.g(repo, "worktree", "add", "-q", there, "feat")
        text = str(self.get(repo, "detached-head"))
        self.assertIn("worktree", text)
        self.assertNotIn("git switch feat", text)

    def test_sparse_checkout(self):
        repo = self.make("merge-conflict")
        self.assertNotIn("--sparse", str(self.get(repo, "merge")))
        self.g(repo, "config", "core.sparseCheckout", "true")
        f = self.get(repo, "merge")
        self.assertIn("--sparse", f.options[0].steps[0].note)
        self.assertIn("<<<<", str(f))

    def test_local_upstream_is_not_called_the_server(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "topic", "--track", "main")
        sandbox.commit(repo, "a.py", "a = 1\n", "On topic")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "b.py", "b = 1\n", "On main")
        self.g(repo, "switch", "-q", "topic")
        f = self.get(repo, "diverged")
        self.assertNotIn("server", str(f))
        self.assertNotIn("push", str(f))
        self.run_option(repo, f, "rebase")
        self.assertEqual(self.g(repo, "log", "-2", "--format=%s"), "On topic\nOn main")

    def test_conflict_markers_that_are_staged(self):
        """`git add .` in the middle of a conflict, and git is happy to commit the <<<<<<< lines."""
        for name, fid, key in (("merge-conflict", "merge", "finish"), ("rebase-conflict", "rebase", "continue"),
                               ("cherry-pick-conflict", "cherry-pick", "finish")):
            with self.subTest(name):
                repo = self.make(name)
                self.g(repo, "add", ".")
                opt = next(o for o in self.get(repo, fid).options if o.key == key)
                self.assertIn("app.py", opt.steps[0].note)
                self.assertIn("<<<<<<<", opt.steps[0].note)
                self.assertNotIn("no conflicts left", str(self.get(repo, fid)))
                sandbox.write(repo, "app.py", "Title\n=======\nsolved\n")
                self.g(repo, "add", ".")
                self.assertNotIn("<<<<<<<", str(next(o for o in self.get(repo, fid).options if o.key == key)))

    def test_lost_commits_on_a_branch_without_commits(self):
        repo = self.make("wrong-branch")
        self.g(repo, "update-ref", "-d", "HEAD")
        f = self.get(repo, "lost-commits")
        self.assertEqual([o.key for o in f.options], ["rescue"])
        self.assertNotIn("no lost commits seen", render_text(Repo(repo), self.findings(repo)))
        self.assertNotIn("last-action", self.ids(repo))  # nothing to undo here: that was another branch
        self.run_option(repo, f, "rescue")
        self.assertNotIn("lost-commits", self.ids(repo))
        repo = self.make("clean")
        sandbox.commit(repo, "a.py", "x\n", "Allow a range -> 10 -2000 in the parser")
        self.g(repo, "update-ref", "-d", "HEAD")
        self.assertIn("Allow a range", self.get(repo, "lost-commits").title)
        repo = self.make("detached-work")
        sandbox.commit(repo, "more.py", "x = 1\n", "More")  # two: one that is made in the same second as another looks like a copy of it
        self.g(repo, "switch", "-q", "--orphan", "pages")
        self.run_option(repo, self.get(repo, "lost-commits"), "rescue")
        repo = self.make("clean")  # nothing is lost here
        self.g(repo, "switch", "-q", "--orphan", "pages")
        self.assertNotIn("lost-commits", self.ids(repo))

    def test_push_after_a_pull_when_the_branch_has_another_name(self):
        def push_command(repo):
            f = self.get(repo, "diverged")
            self.assertNotIn("will be rejected", f.why)
            self.run_option(repo, f, "rebase")
            note = [s.note for s in f.options[0].steps if s.cmd][-1]
            sandbox.git(repo, *shlex.split(note.split("`")[1])[1:])
        repo = self.make("diverged")
        self.g(repo, "branch", "-m", "trunk")
        self.g(repo, "config", "push.default", "upstream")
        self.g(repo, "switch", "-qc", "feature", "--track", "origin/main")
        self.g(repo, "reset", "-q", "--hard", "trunk")
        before = self.g(repo, "ls-remote", "origin", "refs/heads/main").split()[0]
        push_command(repo)  # never feature commits to main
        self.assertEqual(self.g(repo, "ls-remote", "origin", "refs/heads/main").split()[0], before)
        self.assertEqual(self.g(repo, "ls-remote", "origin", "refs/heads/feature").split()[0], self.g(repo, "rev-parse", "HEAD"))
        for key in ("rebase", "merge"):  # the branch is on the server already
            repo = self.make("diverged")
            self.g(repo, "switch", "-qc", "feature", "--track", "origin/main")
            self.g(repo, "reset", "-q", "--hard", "main")
            self.g(repo, "push", "-q", "origin", "feature")
            f = self.get(repo, "diverged")
            self.run_option(repo, f, key)
            note = [s.note for s in next(o for o in f.options if o.key == key).steps if s.cmd][-1]
            self.g(repo, *shlex.split(note.split("`")[1])[1:])
            self.assertEqual(self.g(repo, "ls-remote", "origin", "refs/heads/feature").split()[0], self.g(repo, "rev-parse", "HEAD"))
        repo = self.make("diverged")
        self.g(repo, "push", "-q", "origin", "origin/main:refs/heads/work")
        self.g(repo, "switch", "-qc", "mine", "main")
        self.g(repo, "fetch", "-q")
        self.g(repo, "branch", "-q", "--set-upstream-to=origin/work")
        push_command(repo)
        self.assertEqual(self.g(repo, "ls-remote", "origin", "refs/heads/work").split()[0], self.g(repo, "rev-parse", "HEAD"))

    def test_push_to_a_fork(self):
        repo = self.make("wrong-branch")
        self.g(repo, "init", "-q", "--bare", "../fork.git")
        self.g(repo, "remote", "add", "fork", "../fork.git")
        self.g(repo, "config", "remote.pushDefault", "fork")
        self.assertIn("commits-on-main", self.ids(repo))
        self.g(repo, "push", "-q")
        self.assertNotIn("commits-on-main", self.ids(repo))
        self.g(repo, "switch", "-qc", "topic")
        sandbox.commit(repo, "t.py", "x\n", "Topic")
        f = self.get(repo, "no-upstream")
        self.assertNotIn("will fail", f.why)
        self.assertIn(" fork ", f.options[0].steps[0].cmd)
        self.g(repo, "push", "-q")
        self.assertNotIn("no-upstream", self.ids(repo))

    def test_delete_conflict_in_a_sparse_checkout(self):
        repo = self.make("modify-delete")
        self.assertNotIn("--sparse", str(self.findings(repo)))
        self.g(repo, "config", "core.sparseCheckout", "true")
        self.assertIn("--sparse", self.get(repo, "modify-delete").why)
        self.assertIn("--sparse", self.get(repo, "merge").options[0].steps[0].note)

    def test_folder_of_a_worktree_that_is_gone(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-qc", "feat")
        self.g(repo, "switch", "-q", "--detach")
        there, other = os.path.join(self.dest, "there"), os.path.join(self.dest, "other")
        self.g(repo, "worktree", "add", "-q", there, "feat")
        self.g(repo, "worktree", "add", "-q", "--detach", other)
        os.rename(there, there + "2")
        os.rename(other, other + "2")
        step, = next(o for o in self.get(repo, "detached-head").options if o.key == "back").steps
        self.assertIsNone(step.cmd)  # a prune would lose what is staged in a folder that was only moved
        self.assertIn("git worktree repair", step.note)
        self.assertIn("other", step.note)
        self.g(repo, "worktree", "prune")
        self.run_option(repo, self.get(repo, "detached-head"), "back")
        self.assertEqual(self.g(repo, "branch", "--show-current"), "feat")

    def test_edits_that_git_was_told_to_ignore(self):
        repo = self.make("clean")
        self.assertNotIn("assume-unchanged", str(self.findings(repo)))
        for text in ("one\n", "two\n"):
            sandbox.commit(repo, "config.ini", text, text)
        self.g(repo, "reset", "-q", "--hard", "HEAD~1")
        self.g(repo, "update-index", "--assume-unchanged", "config.ini")
        sandbox.write(repo, "config.ini", "mine\n")
        f = self.get(repo, "lost-commits")
        opt = next(o for o in f.options if o.key == "reset-to")
        self.assertIn("config.ini", opt.steps[0].note)
        self.assertIsNone(opt.steps[0].cmd)
        self.run_option(repo, f, "reset-to")
        self.assertEqual(read(os.path.join(repo, "config.ini")), "two\n")

    def test_stash_conflict_during_a_planned_stop(self):
        repo = self.make("clean")
        for text in ("one\n", "two\n"):
            sandbox.commit(repo, "a.txt", text, text)
        sandbox.git(repo, "-c", "sequence.editor=sed -i.bak '1s/^pick/edit/'", "rebase", "-i", "HEAD~2")
        sandbox.write(repo, "a.txt", "stashed\n")
        self.g(repo, "stash")
        sandbox.commit(repo, "a.txt", "mine\n", "Another change")
        sandbox.git(repo, "stash", "pop", check=False)
        f = self.get(repo, "rebase")
        self.assertIn("'theirs' is the stash", f.why)
        self.assertNotIn("rebasing ONTO", f.why)
        self.assertIn("git stash list", str(f.options[0].steps))
        sandbox.write(repo, "a.txt", "solved\n")
        for step in f.options[0].steps[:-1]:  # to the end, where the next commit can have a conflict of its own
            if step.cmd:
                self.g(repo, *shlex.split(step.cmd)[1:], *(["-m", "Solved"] if step.cmd == "git commit" else []))
        sandbox.git(repo, "rebase", "--continue", check=False)
        self.assertNotIn("stash that you applied", str(self.findings(repo)))

    def test_commit_made_during_a_bisect(self):
        repo = self.make("bisect")
        sandbox.commit(repo, "fix.txt", "fix\n", "Fix the bug")
        made = self.g(repo, "rev-parse", "HEAD")
        f = self.get(repo, "bisect")
        self.assertEqual(f.options[0].risk, SAFE)
        self.run_option(repo, f, "reset")
        self.assertEqual(self.g(repo, "rev-parse", "rescued-work"), made)
        self.assertEqual(self.g(repo, "branch", "--show-current"), "main")

    def test_bisect_of_commits_without_a_branch(self):
        repo = self.make("clean")
        for i in range(6):
            sandbox.commit(repo, "a.py", "x = %d\n" % i, "Step %d" % i)
        bad = self.g(repo, "rev-parse", "HEAD")
        self.g(repo, "reset", "-q", "--hard", "origin/main")
        self.g(repo, "bisect", "start", bad, "main")
        self.assertNotIn("rescued", str(self.get(repo, "bisect").options))

    def test_fresh_submodule_gets_no_way_back(self):
        repo, lib = self.with_submodule()
        self.g(lib, "switch", "-q", "--detach", "HEAD~1")
        self.assertNotIn("last-action", self.ids(lib))

    def test_other_locks(self):
        for name in ("HEAD.lock", "config.lock", "packed-refs.lock", "refs/heads/main.lock"):
            with self.subTest(name):
                repo = self.make("clean")
                open(os.path.join(repo, ".git", name), "w").close()
                f = self.get(repo, "index-lock")
                self.assertIn(os.path.basename(name), f.why)
                self.run_option(repo, f, "remove-lock")
                self.assertEqual(self.ids(repo), [])

    def test_merge_on_a_detached_head(self):
        """`git switch -c x` is refused while a merge is waiting, so do not call it [safe]."""
        repo = self.make("merge-conflict")
        self.g(repo, "merge", "--abort")
        self.g(repo, "switch", "-q", "--detach")
        sandbox.commit(repo, "x.py", "x = 1\n", "On no branch")
        sandbox.git(repo, "merge", "feature", check=False)
        self.assertEqual(self.ids(repo), ["merge"])
        self.run_option(repo, self.get(repo, "merge"), "abort")
        self.assertIn("detached-head", self.ids(repo))

    def test_no_hard_reset_to_a_lost_commit_during_a_merge(self):
        repo = self.make("merge-conflict")
        self.g(repo, "merge", "--abort")
        sandbox.commit(repo, "x.py", "x = 1\n", "Lost")
        self.assertNotIn("lost-commits", self.ids(repo))
        self.g(repo, "reset", "-q", "--hard", "HEAD~1")
        self.assertEqual([o.key for o in self.get(repo, "lost-commits").options], ["rescue", "reset-to"])
        sandbox.git(repo, "merge", "feature", check=False)
        self.assertEqual([o.key for o in self.get(repo, "lost-commits").options], ["rescue"])

    def rebase_i(self, repo, todo):
        """`git rebase -i HEAD~2`, with `todo` put after the first commit in the list, or "edit" for that commit itself."""
        script = "sed -i.bak '1s/^pick/edit/'" if todo == "edit" else "sed -i.bak '1a\\\n%s\n'" % todo
        with mock.patch.dict(sandbox.IDENT, GIT_SEQUENCE_EDITOR=script):
            sandbox.git(repo, "rebase", "-i", "HEAD~2", check=False)

    def test_rebase_stopped_on_purpose(self):
        """--skip does not leave out the commit then, so it must not be offered as "drop this commit"."""
        for todo, says in (("edit", "with `edit`"), ("break", "`break`"), ("exec false", "command failed: `false`")):
            with self.subTest(todo):
                repo = self.make("clean")
                self.rebase_i(repo, todo)
                f = self.get(repo, "rebase")
                self.assertIn(says, f.why)
                self.assertEqual([o.key for o in f.options], ["continue", "abort"])
                self.run_option(repo, f, "continue")
                self.assertEqual(self.g(repo, "log", "--format=%s").split("\n"), ["Add tests", "Add login form", "Add app skeleton"])

    def test_rebase_stopped_on_purpose_and_then_edited(self):
        for todo, stage in (("edit", False), ("break", False), ("break", True), ("exec false", True)):
            with self.subTest(todo, stage=stage):
                repo = self.make("clean")
                self.rebase_i(repo, todo)
                sandbox.write(repo, "app.py", "edited during the rebase\n")
                if stage:
                    self.g(repo, "add", "app.py")
                self.assertNotEqual(sandbox.git(repo, "rebase", "--continue", check=False).returncode, 0)
                f = self.get(repo, "rebase")
                self.assertIn("git add", f.options[0].steps[0].note)
                self.assertEqual("--amend" in f.options[0].steps[0].note, todo != "edit")
                self.g(repo, "add", "app.py")
                if todo != "edit":
                    self.g(repo, "commit", "-q", "--amend", "--no-edit")
                self.run_option(repo, f, "continue")
                self.assertEqual(self.g(repo, "show", "HEAD~1:app.py"), "edited during the rebase")

    def test_give_up_with_many_files_that_were_edited_again(self):
        """git refuses to go back while one of them is not staged. All names have to be there, also odd ones."""
        many = ["-x"] + ["f%d" % n for n in range(9)]
        for name, fid, key in (("merge-conflict", "merge", "abort"), ("squash-conflict", "unresolved", "undo"),
                               ("stash-conflict", "stash-conflict", "undo")):
            with self.subTest(name):
                repo = self.make(name)
                for f in many:
                    sandbox.write(repo, f, "staged\n")
                self.g(repo, "add", "--", *many)
                for f in many:
                    sandbox.write(repo, f, "edited again\n")
                self.run_option(repo, self.get(repo, fid), key)
                self.assertNotIn(fid, self.ids(repo))

    def test_no_switch_on_a_detached_head_with_conflicts(self):
        repo = self.make("squash-conflict")
        self.g(repo, "reset", "-q", "--merge")
        self.g(repo, "switch", "-q", "--detach")
        sandbox.git(repo, "merge", "--squash", "feature", check=False)
        self.assertEqual(self.ids(repo), ["unresolved"])

    def test_cherry_pick_that_stopped_during_a_rebase(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-qc", "other", "HEAD~2")
        sandbox.commit(repo, "login.py", "other\n", "Other")
        self.g(repo, "switch", "-q", "-")
        self.rebase_i(repo, "edit")
        sandbox.git(repo, "cherry-pick", "other", check=False)
        f = self.get(repo, "rebase")
        self.assertEqual([o.key for o in f.options], ["continue", "abort"])
        sandbox.write(repo, "login.py", "both\n")
        self.run_option(repo, f, "continue")
        self.assertEqual(self.g(repo, "log", "--format=%s").split("\n"),
                         ["Add tests", "Other", "Add login form", "Add app skeleton"])

    def test_rebase_with_an_untracked_file_in_the_way(self):
        repo = self.make("clean")
        self.rebase_i(repo, "break")
        sandbox.write(repo, "test_app.py", "mine\n")
        sandbox.git(repo, "rebase", "--continue", check=False)
        f = self.get(repo, "rebase")
        self.assertIn("untracked file", f.options[0].steps[0].note)
        os.rename(os.path.join(repo, "test_app.py"), os.path.join(repo, "mine.py"))
        self.run_option(repo, f, "continue")
        self.assertEqual(self.g(repo, "log", "-1", "--format=%s"), "Add tests")

    def test_leave_bisect(self):
        repo = self.make("bisect")
        self.run_option(repo, self.get(repo, "bisect"), "reset")
        self.assertEqual(self.g(repo, "branch", "--show-current"), "main")

    def test_git_has_more_to_say_than_not_a_repository(self):
        for name, text, says in ((".git/config", "[core\n", "bad config"), (".git/HEAD", "", "There is a .git here")):
            with self.subTest(name):
                repo = self.make("clean")
                sandbox.write(repo, name, text)
                with self.assertRaisesRegex(NotARepo, says):
                    Repo(repo)

    def test_more_lost_commits_than_shown(self):
        repo = self.make("clean")
        for i in range(5):
            self.g(repo, "switch", "-q", "--detach", "main")
            sandbox.commit(repo, "n%d.py" % i, "x\n", "Lost %d" % i)
        self.g(repo, "switch", "-q", "main")
        lost = [f for f in self.findings(repo) if f.id == "lost-commits"]
        self.assertIn("more than these three", lost[-1].why)
        self.assertNotIn("more than", lost[0].why)

    def test_a_new_branch_without_commits(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "--orphan", "new")
        self.assertIn("other branches do", render_text(Repo(repo), self.findings(repo)))

    def test_many_dropped_stashes_do_not_start_a_process_each(self):
        repo = self.make("dropped-stash")
        for i in range(12):
            sandbox.write(repo, "app.py", "%d\n" % i)
            self.g(repo, "stash", "push", "-q", "-m", "n%d" % i)
        self.g(repo, "stash", "clear")
        with mock.patch("subprocess.run", side_effect=subprocess.run) as run:
            self.findings(repo)
            without = run.call_count
            found = [f for f in self.findings(repo, deep=True) if f.id == "dropped-stash"]
            self.assertLess(run.call_count - 2 * without, 25)
        self.assertEqual(len(found), 3)

    def test_abort_after_an_edit_to_a_file_that_merged_cleanly(self):
        for op in ("merge", "cherry-pick"):
            with self.subTest(op):
                repo = self.make("clean")
                self.g(repo, "switch", "-qc", "other", "HEAD~1")
                sandbox.write(repo, "new.py", "new\n")
                sandbox.git(repo, "add", "new.py")
                sandbox.commit(repo, "app.py", "other\n", "Other")
                self.g(repo, "switch", "-q", "-")
                sandbox.commit(repo, "app.py", "mine\n", "Mine")
                before = self.g(repo, "rev-parse", "HEAD")
                sandbox.git(repo, op, "other", check=False)
                sandbox.write(repo, "new.py", "edited\n")
                self.run_option(repo, self.get(repo, op), "abort")
                self.assertEqual((self.g(repo, "rev-parse", "HEAD"), self.g(repo, "status", "--porcelain")), (before, ""))

    def test_a_patch_that_does_not_fit(self):
        repo = self.make("clean")
        sandbox.commit(repo, "app.py", "def greet():\n    return 'patched'\n", "Patch")
        with open(os.path.join(self.dest, "p.patch"), "w", newline="\n") as f:
            f.write(self.g(repo, "format-patch", "-1", "--stdout") + "\n\n")
        self.g(repo, "reset", "-q", "--hard", "HEAD~1")
        sandbox.commit(repo, "app.py", "something else\n", "Other")
        sandbox.git(repo, "am", os.path.join(self.dest, "p.patch"), check=False)
        f = self.get(repo, "am")
        self.assertIn("nothing of it was applied", f.options[0].steps[0].note)
        sandbox.write(repo, "app.py", "patched by hand\n")
        self.g(repo, "add", "app.py")
        self.assertNotIn("nothing of it", str(self.get(repo, "am")))
        self.run_option(repo, f, "finish")
        self.assertEqual(self.g(repo, "log", "-1", "--format=%s"), "Patch")

    def test_diverged_rebase_then_push_works(self):
        repo = self.make("diverged")
        self.run_option(repo, self.get(repo, "diverged"), "rebase")
        self.assertNotIn("diverged", self.ids(repo))
        self.g(repo, "push", "-q")

    def test_diverged_merge_then_push_works(self):
        repo = self.make("diverged")
        self.run_option(repo, self.get(repo, "diverged"), "merge")
        self.assertNotIn("diverged", self.ids(repo))
        self.g(repo, "push", "-q")

    def test_force_with_lease_after_amend(self):
        repo = self.make("rewritten-after-push")
        self.assertNotEqual(sandbox.git(repo, "push", check=False).returncode, 0)
        mine = self.g(repo, "rev-parse", "HEAD")
        self.run_option(repo, self.get(repo, "rewritten-after-push"), "force")
        self.assertEqual(self.g(repo, "ls-remote", "origin", "refs/heads/feature").split()[0], mine)
        self.assertNotIn("rewritten-after-push", self.ids(repo))

    def test_force_with_lease_does_not_delete_a_teammates_push(self):
        repo = self.make("rewritten-after-push")
        f = self.get(repo, "rewritten-after-push")
        mate = sandbox.other_clone(self.dest, os.path.join(self.dest, "origin.git"))
        self.g(mate, "switch", "-q", "feature")
        sandbox.commit(mate, "docs.md", "# docs\n", "Add docs")
        self.g(mate, "push", "-q")
        cmd = next(o for o in f.options if o.key == "force").steps[1].cmd
        self.assertNotEqual(sandbox.git(repo, *shlex.split(cmd)[1:], check=False).returncode, 0)
        # also after an editor fetched in the background
        self.g(repo, "fetch", "-q")
        self.assertNotEqual(sandbox.git(repo, *shlex.split(cmd)[1:], check=False).returncode, 0)

    def test_force_with_lease_pushes_only_this_branch(self):
        repo = self.make("rewritten-after-push")
        self.g(repo, "branch", "-m", "local-name")
        self.g(repo, "config", "push.default", "matching")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "wip.py", "x\n", "Not ready")
        self.g(repo, "switch", "-q", "local-name")
        before = self.g(repo, "ls-remote", "origin", "refs/heads/main")
        self.run_option(repo, self.get(repo, "rewritten-after-push"), "force")
        self.assertEqual(self.g(repo, "ls-remote", "origin", "refs/heads/main"), before)
        self.assertEqual(self.g(repo, "ls-remote", "origin", "refs/heads/feature").split()[0],
                         self.g(repo, "rev-parse", "HEAD"))

    def test_force_with_lease_when_tags_look_like_the_branch_and_the_old_commit(self):
        repo = self.make("rewritten-after-push")
        old = self.g(repo, "rev-parse", "origin/feature")
        self.g(repo, "tag", "feature", "main")
        self.g(repo, "tag", "origin/feature", "main")
        self.g(repo, "tag", old[:7], "main")
        mine = self.g(repo, "rev-parse", "HEAD")
        f = self.get(repo, "rewritten-after-push")
        self.run_option(repo, f, "force")
        self.assertEqual(self.g(repo, "ls-remote", "origin", "refs/heads/feature").split()[0], mine)
        self.g(repo, "update-ref", "refs/remotes/origin/feature", old)
        self.run_option(repo, f, "server")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD"), old)

    def test_go_back_to_the_servers_version(self):
        repo = self.make("rewritten-after-push")
        self.run_option(repo, self.get(repo, "rewritten-after-push"), "server")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD"), self.g(repo, "rev-parse", "origin/feature"))
        self.assertNotIn("rewritten-after-push", self.ids(repo))

    def test_pull_when_behind(self):
        repo = self.make("behind")
        self.run_option(repo, self.get(repo, "behind"), "pull")
        self.assertEqual(self.g(repo, "rev-list", "--count", "HEAD..origin/main"), "0")
        self.assertEqual(self.g(repo, "log", "-1", "--format=%s"), "Add FAQ")

    def test_remove_stale_lock(self):
        repo = self.make("lock-file")
        sandbox.write(repo, "x.txt", "x")
        self.assertNotEqual(sandbox.git(repo, "add", "x.txt", check=False).returncode, 0)
        self.run_option(repo, self.get(repo, "index-lock"), "remove-lock")
        self.assertEqual(sandbox.git(repo, "add", "x.txt", check=False).returncode, 0)

    def test_undo_amend(self):
        repo = self.make("amended")
        self.run_option(repo, self.get(repo, "last-action"), "undo")
        self.assertEqual(self.g(repo, "log", "-1", "--format=%s"), "Add notes")

    def test_undo_plain_commit(self):
        repo = self.make("clean")
        sandbox.commit(repo, "oops.py", "x\n", "Oops")
        self.run_option(repo, self.get(repo, "last-action"), "undo")
        self.assertEqual(self.g(repo, "log", "-1", "--format=%s"), "Add tests")
        self.assertIn("oops.py", self.g(repo, "diff", "--cached", "--name-only"))

    def test_undo_a_merge(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "f.py", "f\n", "Feature work")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "m.py", "m\n", "Main work")
        before = self.g(repo, "rev-parse", "HEAD")
        self.g(repo, "merge", "-q", "--no-edit", "feature")
        self.run_option(repo, self.get(repo, "last-action"), "undo")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD"), before)

    def test_undo_a_rebase(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "a.py", "a\n", "Add a")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "c.py", "c\n", "Add c")
        self.g(repo, "switch", "-q", "feature")
        before = self.g(repo, "rev-parse", "HEAD")
        self.g(repo, "rebase", "-q", "main")
        self.run_option(repo, self.get(repo, "last-action"), "undo")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD"), before)

    def test_switch_back(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "other")
        self.run_option(repo, self.get(repo, "last-action"), "back")
        self.assertEqual(self.g(repo, "branch", "--show-current"), "main")

    def test_the_safer_way_before_a_hard_reset_keeps_new_files(self):
        # after a plain `git reset HEAD~1` the files of that commit are new files, which a plain `git stash` leaves out
        repo = self.make("clean")
        sandbox.commit(repo, "new.py", "one\n", "Add new")
        self.g(repo, "reset", "-q", "HEAD~1")
        sandbox.write(repo, "new.py", "newer edit\n")
        f = self.get(repo, "lost-commits")
        note = next(o for o in f.options if o.key == "reset-to").steps[0].note
        self.assertIn("git stash", note)
        self.g(repo, *shlex.split(note.split("`")[1])[1:])
        self.run_option(repo, f, "reset-to")
        self.assertEqual(self.g(repo, "show", "stash@{0}^3:new.py"), "newer edit")

    def test_undo_a_merge_keeps_staged_work(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, "f.py", "f\n", "Feature work")
        self.g(repo, "switch", "-q", "main")
        before = self.g(repo, "rev-parse", "HEAD")
        self.g(repo, "merge", "-q", "--no-ff", "--no-edit", "feature")
        sandbox.write(repo, "new.py", "new work\n")
        sandbox.write(repo, "app.py", "edited\n")
        self.g(repo, "add", "-A")
        self.assertEqual(self.get(repo, "last-action").options[0].risk, HISTORY)
        sandbox.write(repo, "login.py", "staged\n")
        self.g(repo, "add", "-A")
        sandbox.write(repo, "login.py", "newer\n")
        undo = self.get(repo, "last-action").options[0]
        self.assertEqual(undo.risk, LOSES)
        self.run_option(repo, self.get(repo, "last-action"), "undo")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD"), before)
        self.assertEqual(read(os.path.join(repo, "new.py")), "new work\n")
        self.assertEqual(read(os.path.join(repo, "app.py")), "edited\n")

    def test_undo_a_rebase_with_a_reset_in_the_middle(self):
        # splitting a commit needs `git reset HEAD~`, which overwrites ORIG_HEAD
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.write(repo, "a.py", "a\n")
        sandbox.commit(repo, "b.py", "b\n", "Add a and b")
        self.g(repo, "add", "-A")
        self.g(repo, "commit", "-q", "--amend", "--no-edit")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, "c.py", "c\n", "Add c")
        self.g(repo, "switch", "-q", "feature")
        before = self.g(repo, "rev-parse", "HEAD")
        with mock.patch.dict(sandbox.IDENT, GIT_SEQUENCE_EDITOR="sed -i.bak 's/^pick/edit/'"):
            self.g(repo, "rebase", "-q", "-i", "main")
        self.g(repo, "reset", "-q", "HEAD~1")
        sandbox.commit(repo, "a.py", "a\n", "Add a")
        sandbox.commit(repo, "b.py", "b\n", "Add b")
        self.g(repo, "rebase", "--continue")
        self.run_option(repo, self.get(repo, "last-action"), "undo")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD"), before)

    def test_undo_pull_rebase(self):
        repo = self.make("diverged")
        before = self.g(repo, "rev-parse", "HEAD")
        self.g(repo, "pull", "-q", "--rebase")
        self.assertNotEqual(self.g(repo, "rev-parse", "HEAD"), before)
        self.run_option(repo, self.get(repo, "last-action"), "undo")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD"), before)

    def test_a_rebase_without_changes_does_not_undo_the_one_before(self):
        repo = self.make("diverged")
        with mock.patch.dict(sandbox.IDENT, GIT_COMMITTER_DATE="%d +0000" % (time.time() - 60)):
            self.g(repo, "pull", "-q", "--rebase")
        self.g(repo, "rebase", "-q", "-i", "HEAD~1")
        self.assertNotIn("last-action", self.ids(repo))

    def test_no_reset_is_suggested_after_a_stash(self):
        # `git stash` writes "reset: moving to HEAD" in the reflog; undoing that only destroys newer edits
        repo = self.make("clean")
        sandbox.write(repo, "app.py", "idea\n")
        self.g(repo, "stash")
        sandbox.write(repo, "app.py", "newer edit\n")
        self.assertNotIn("last-action", self.ids(repo))

    def test_switch_back_to_a_detached_head(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "--detach", "HEAD~1")
        before = self.g(repo, "rev-parse", "HEAD")
        self.g(repo, "switch", "-q", "main")
        self.run_option(repo, self.get(repo, "last-action"), "back")
        self.assertEqual(self.g(repo, "rev-parse", "HEAD"), before)

    def test_no_way_back_to_a_deleted_branch(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "other")
        self.g(repo, "switch", "-q", "main")
        self.g(repo, "branch", "-q", "-d", "other")
        self.assertNotIn("last-action", self.ids(repo))

    def test_apply_dropped_stash(self):
        repo = self.make("dropped-stash")
        self.run_option(repo, self.get(repo, "dropped-stash", deep=True), "apply")
        self.assertIn("half-finished idea", read(os.path.join(repo, "app.py")))

    def test_resolve_a_stash_conflict_then_drop(self):
        repo = self.make("stash-conflict")
        f = self.get(repo, "stash-conflict")
        self.assertNotEqual(sandbox.git(repo, "commit", "-m", "x", check=False).returncode, 0)
        sandbox.write(repo, "app.py", "both\n")
        self.run_option(repo, f, "resolve")
        self.assertNotIn("stash-conflict", self.ids(repo))
        self.run_option(repo, f, "drop")
        self.assertEqual(self.g(repo, "stash", "list"), "")
        self.g(repo, "commit", "-q", "-m", "Both")
        self.assertEqual(self.g(repo, "show", "HEAD:app.py"), "both")
        self.assertIn("demo", self.g(repo, "show", "HEAD:login.py"))

    def test_take_the_stash_version(self):
        repo = self.make("stash-conflict")
        self.run_option(repo, self.get(repo, "stash-conflict"), "theirs")
        self.assertIn("hi from the stash", read(os.path.join(repo, "app.py")))
        self.assertNotIn("<<<<", read(os.path.join(repo, "app.py")))
        self.assertNotIn("stash-conflict", self.ids(repo))

    def test_undo_a_conflicted_stash_pop(self):
        repo = self.make("stash-conflict")
        sandbox.write(repo, "test_app.py", "edited after the pop\n")
        self.run_option(repo, self.get(repo, "stash-conflict"), "undo")
        self.assertIn("hello from main", read(os.path.join(repo, "app.py")))
        self.assertEqual(self.g(repo, "status", "--porcelain"), "M test_app.py")
        self.assertIn("hi from the stash", self.g(repo, "show", "stash@{0}:app.py"))

    def test_stash_conflict_in_many_files_from_a_subfolder(self):
        repo = self.make("clean")
        sub = os.path.join(repo, "sub")
        os.mkdir(sub)
        names = ["n%02d.txt" % i for i in range(10)]
        for text in ("old\n", "stash\n", "main\n"):
            for name in names:
                sandbox.write(sub, name, text)
            self.g(repo, "add", "-A")
            self.g(repo, *(["stash", "push", "-q"] if text == "stash\n" else ["commit", "-q", "-m", text]))
        sandbox.git(repo, "stash", "pop", check=False)
        self.run_option(sub, self.get(sub, "stash-conflict"), "theirs")
        self.assertNotIn("stash-conflict", self.ids(repo))
        self.assertEqual({read(os.path.join(sub, name)) for name in names}, {"stash\n"})

    def test_unstage_keeps_edits(self):
        repo = self.make("staged-mistake")
        self.run_option(repo, self.get(repo, "staged"), "unstage")
        self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "")
        self.assertTrue(os.path.exists(os.path.join(repo, "secrets.env")))

    def test_unstage_before_the_first_commit(self):
        for n in (1, 9):
            with self.subTest(n):
                repo = os.path.join(self.make("clean"), "new")
                self.g(os.path.dirname(repo), "init", "-q", repo)
                for i in range(n):
                    sandbox.write(repo, "n%d.txt" % i, "x")
                self.g(repo, "add", "-A")
                self.run_option(repo, self.get(repo, "staged"), "unstage")
                self.assertEqual(self.g(repo, "ls-files"), "")
                self.assertEqual(read(os.path.join(repo, "n0.txt")), "x")

    def test_unstage_a_renamed_file(self):
        repo = self.make("clean")
        self.g(repo, "mv", "app.py", "main.py")
        self.run_option(repo, self.get(repo, "staged"), "unstage")
        self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "")
        self.assertTrue(os.path.exists(os.path.join(repo, "main.py")))

    def test_push_new_branch(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "topic")
        sandbox.commit(repo, "t.py", "t\n", "Topic")
        self.run_option(repo, self.get(repo, "no-upstream"), "push")
        self.assertEqual(self.g(repo, "rev-parse", "--abbrev-ref", "@{u}"), "origin/topic")

    def test_filenames_with_shell_characters_are_quoted(self):
        repo = self.make("clean")
        names = ["my notes.txt", "Pat's $notes.txt", "a & b.txt", "caf\u00e9.txt"]
        for name in names:
            sandbox.write(repo, name, "x")
        self.g(repo, "add", "--", *names)
        self.run_option(repo, self.get(repo, "staged"), "unstage")
        self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "")
        for name in names:
            self.assertEqual(read(os.path.join(repo, name)), "x")

    def test_filename_that_looks_like_an_option_is_not_one(self):
        # Without "--" this file name turns the unstage command into one that discards edits.
        repo = self.make("clean")
        sandbox.write(repo, "app.py", "edited but not committed\n")
        sandbox.write(repo, "--worktree", "x")
        self.g(repo, "add", "--", "app.py", "--worktree")
        self.run_option(repo, self.get(repo, "staged"), "unstage")
        self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "")
        self.assertEqual(read(os.path.join(repo, "app.py")), "edited but not committed\n")

    def test_conflicted_filename_is_quoted_and_not_an_option(self):
        repo = self.make("clean")
        name = "--caf\u00e9 it's $x.txt"
        for branch, text in (("feature", "one\n"), ("main", "two\n")):
            self.g(repo, "switch", "-q", *(["-c"] if branch == "feature" else []), branch)
            sandbox.write(repo, name, text)
            self.g(repo, "add", "--", name)
            self.g(repo, "commit", "-q", "-m", "Add on " + branch)
        sandbox.git(repo, "merge", "feature", check=False)
        sandbox.write(repo, name, "both\n")
        self.run_option(repo, self.get(repo, "merge"), "finish")
        self.assertNotIn("merge", self.ids(repo))
        self.assertEqual(self.g(repo, "show", "HEAD:" + name), "both")

    def test_unstage_many_files(self):
        for n in (6, 7, 20):
            with self.subTest(n):
                repo = self.make("clean")
                names = ["n%02d.txt" % i for i in range(n)]
                for name in names:
                    sandbox.write(repo, name, "x")
                self.g(repo, "add", "--", *names)
                self.run_option(repo, self.get(repo, "staged"), "unstage")
                self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "")
                for name in names:
                    self.assertEqual(read(os.path.join(repo, name)), "x")

    def test_unstage_is_not_called_safe_when_the_staged_version_is_the_only_one(self):
        for n in (1, 9):
            with self.subTest(n):
                repo = self.make("clean")
                names = ["n%d.txt" % i for i in range(n)]
                for name in names:
                    sandbox.write(repo, name, "x")
                self.g(repo, "add", "--", *names)
                self.assertEqual(self.get(repo, "staged").options[0].risk, SAFE)
                os.remove(os.path.join(repo, "n0.txt"))
                opt = self.get(repo, "staged").options[0]
                self.assertEqual(opt.risk, LOSES)
                self.assertIn("1 of them changed or deleted again", opt.steps[0].note)

    def test_unstage_many_files_from_a_subfolder(self):
        repo = self.make("clean")
        sub = os.path.join(repo, "sub")
        os.mkdir(sub)
        for i in range(9):
            sandbox.write(repo if i % 2 else sub, "n%d.txt" % i, "x")
        self.g(repo, "add", "-A")
        self.run_option(sub, self.get(sub, "staged"), "unstage")
        self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "")

    def test_finish_a_merge_with_many_conflicts(self):
        for n in (8, 9, 20):
            with self.subTest(n):
                repo = self.make("clean")
                names = ["n%02d.txt" % i for i in range(n)]
                for branch in ("feature", "main"):
                    self.g(repo, "switch", "-q", *(["-c"] if branch == "feature" else []), branch)
                    for name in names:
                        sandbox.write(repo, name, branch + "\n")
                    self.g(repo, "add", "--", *names)
                    self.g(repo, "commit", "-q", "-m", "Add on " + branch)
                sandbox.git(repo, "merge", "feature", check=False)
                for name in names:
                    sandbox.write(repo, name, "both\n")
                sandbox.write(repo, "app.py", "edited, not part of the merge\n")
                self.run_option(repo, self.get(repo, "merge"), "finish")
                self.assertNotIn("merge", self.ids(repo))
                self.assertEqual(self.g(repo, "show", "HEAD:" + names[-1]), "both")
                self.assertEqual(self.g(repo, "status", "--porcelain"), "M app.py")


class ThrowsAwayResolutions(helpers.SandboxCase):
    """abort and skip delete conflicts that were fixed by hand, so they must not be called safe."""

    def revert_conflict(self):
        repo = self.make("clean")
        sandbox.commit(repo, "app.py", "one\n", "One")
        sandbox.commit(repo, "app.py", "two\n", "Two")
        sandbox.git(repo, "revert", "--no-edit", "HEAD~1", check=False)
        return repo

    def am_conflict(self):
        repo = self.make("merge-conflict")
        self.g(repo, "merge", "--abort")
        self.g(repo, "format-patch", "-q", "-1", "-o", self.dest, "feature")
        patch = next(n for n in os.listdir(self.dest) if n.endswith(".patch"))
        # on Windows the sandbox files have CRLF; without --keep-cr the patch does not match at all and nothing conflicts
        sandbox.git(repo, "am", "-3", "--keep-cr", os.path.join(self.dest, patch), check=False)
        self.assertEqual(self.g(repo, "diff", "--name-only", "--diff-filter=U"), "app.py")
        return repo

    def test_abort_and_skip_are_labelled(self):
        cases = [("merge", lambda: self.make("merge-conflict"), ["abort"]),
                 ("rebase", lambda: self.make("rebase-conflict"), ["abort", "skip"]),
                 ("cherry-pick", lambda: self.make("cherry-pick-conflict"), ["abort"]),
                 ("revert", self.revert_conflict, ["abort"]),
                 ("am", self.am_conflict, ["abort", "skip"])]
        for fid, build, keys in cases:
            for key in keys:
                with self.subTest(fid + " " + key):
                    repo = build()
                    sandbox.write(repo, "app.py", "fixed by hand\n")
                    f = self.get(repo, fid)
                    self.run_option(repo, f, key)
                    self.assertNotIn("fixed by hand", read(os.path.join(repo, "app.py")))
                    opt = next(o for o in f.options if o.key == key)
                    self.assertEqual(opt.risk, LOSES)
                    self.assertIn("fixed by hand", opt.steps[-1].note)

    def test_rebase_throws_away_edits_in_other_files_too(self):
        for key in ("abort", "skip"):
            with self.subTest(key):
                repo = self.make("rebase-conflict")
                sandbox.write(repo, "login.py", "not part of the conflict\n")
                f = self.get(repo, "rebase")
                self.run_option(repo, f, key)
                self.assertNotIn("not part", read(os.path.join(repo, "login.py")))
                self.assertIn("every edit", next(o for o in f.options if o.key == key).steps[-1].note)

    def test_merge_abort_keeps_unstaged_edits_in_other_files(self):
        repo = self.make("merge-conflict")
        sandbox.write(repo, "login.py", "not part of the conflict\n")
        f = self.get(repo, "merge")
        self.assertIn("anything you staged", f.options[-1].steps[-1].note)
        self.run_option(repo, f, "abort")
        self.assertIn("not part", read(os.path.join(repo, "login.py")))

    def test_finishing_is_still_safe(self):
        repo = self.make("merge-conflict")
        self.assertEqual(self.get(repo, "merge").options[0].risk, SAFE)


if __name__ == "__main__":
    unittest.main()
