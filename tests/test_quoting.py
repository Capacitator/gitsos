"""File names and commit messages are untrusted: they must not change what a command does."""
import os
import shlex
import unittest
from unittest import mock

import helpers
from gitsos import sandbox
from gitsos.detect import q
from gitsos.render import render_json, render_text
from gitsos.repo import Repo

QUOTES = "'\u2018\u2019\u201a\u201b"  # PowerShell accepts any of these as a single quote


def read_powershell_literal(s):
    """Read one single-quoted string like PowerShell does; return (value, what is left after it)."""
    assert s[0] in QUOTES
    value, i = "", 1
    while i < len(s):
        if s[i] in QUOTES:
            if s[i + 1:i + 2] and s[i + 1] in QUOTES:
                i += 1  # two quotes in a row: the second one is part of the value
            else:
                return value, s[i + 1:]
        value += s[i]
        i += 1
    raise AssertionError("string never ends: %r" % s)


NAMES = ["plain.txt", "my notes.txt", "it's.txt", "", "$(calc) `calc` $env:PATH", "a; b & c | d",
         QUOTES, "'; Remove-Item x #", "\u2019; Remove-Item x #", "'\u2019; Remove-Item x #"]


class Quoting(unittest.TestCase):
    def test_powershell(self):
        with mock.patch("gitsos.detect.os.name", "nt"):
            quoted = [q(n) for n in NAMES]
        for name, s in zip(NAMES, quoted):
            with self.subTest(name):
                self.assertEqual(read_powershell_literal(s), (name, ""))

    def test_posix(self):
        with mock.patch("gitsos.detect.os.name", "posix"):
            quoted = [q(n) for n in NAMES]
        for name, s in zip(NAMES, quoted):
            with self.subTest(name):
                self.assertEqual(shlex.split(s), [name])


class ControlCharacters(helpers.SandboxCase):
    @unittest.skipIf(os.name == "nt", "Windows does not allow these file names")
    def test_filename_cannot_fake_an_output_line(self):
        repo = self.make("clean")
        name = "a\x1b[2K\n       $ rm -rf x #"
        sandbox.write(repo, name, "x")
        self.g(repo, "add", "--", name)
        text = render_text(Repo(repo), self.findings(repo))
        self.assertNotIn("\x1b", text)
        self.assertFalse([l for l in text.splitlines() if l.strip().startswith("$ rm")])

    @unittest.skipIf(os.name == "nt", "Windows does not allow these file names")
    def test_printed_command_still_finds_a_file_with_a_newline(self):
        repo = self.make("clean")
        sandbox.write(repo, "two\nlines.txt", "x")
        self.g(repo, "add", "--", "two\nlines.txt")
        self.assertIn("git restore --staged -- 'two?lines.txt'", render_text(Repo(repo), self.findings(repo)))
        self.g(repo, "restore", "--staged", "--", "two?lines.txt")
        self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "")

    def test_right_to_left_characters_are_not_printed(self):
        # with U+202E a terminal shows the rest of the line backwards
        bidi = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "topic" + bidi)
        sandbox.write(repo, "a" + bidi + "gpj.sh", "x")
        self.g(repo, "add", "-A")
        self.g(repo, "commit", "-q", "-m", "Subject " + bidi)
        self.g(repo, "reset", "-q", "--hard", "HEAD~1")
        sandbox.write(repo, "b" + bidi + "gpj.sh", "x")
        self.g(repo, "add", "-A")
        fs = self.findings(repo)
        self.assertEqual({f.id for f in fs}, {"lost-commits", "no-upstream", "staged"})
        text = render_text(Repo(repo), fs)
        self.assertEqual([ascii(ch) for ch in bidi if ch in text], [])
        self.assertIn("branch topic????????????", text)
        self.assertEqual([ch for ch in bidi if ch in render_json(Repo(repo), fs)], [])

    def test_control_character_in_a_branch_name(self):
        # git allows U+009B in a branch name; some terminals read it as the start of an escape sequence
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "topic\x9b2K")
        self.assertNotIn("\x9b", render_text(Repo(repo), self.findings(repo)))

    def test_hebrew_and_arabic_names_are_left_alone(self):
        repo = self.make("clean")
        for name in ("\u05e9\u05dc\u05d5\u05dd.txt", "\u0645\u0631\u062d\u0628\u0627.txt"):
            sandbox.write(repo, name, "x")
            self.g(repo, "add", "--", name)
            self.assertIn(name, render_text(Repo(repo), self.findings(repo)))


@unittest.skipIf(os.name == "nt", "Windows does not allow these file names")
class PathspecCharacters(helpers.SandboxCase):
    """git expands * ? [ and a leading ":" by itself, after the shell is done with the quotes."""

    def conflict_on(self, name):
        repo = self.make("clean")
        sandbox.commit(repo, name, "v = 0\n", "Add file")
        self.g(repo, "switch", "-q", "-c", "feature")
        sandbox.commit(repo, name, "v = 'feature'\n", "Feature")
        self.g(repo, "switch", "-q", "main")
        sandbox.commit(repo, name, "v = 'main'\n", "Main")
        sandbox.git(repo, "merge", "feature", check=False)
        return repo

    def test_file_called_star_does_not_stage_everything(self):
        for name in ("*", ":!app.py", "[a-z]*"):
            with self.subTest(name):
                repo = self.conflict_on(name)
                sandbox.write(repo, name, "v = 'both'\n")
                sandbox.write(repo, ".env", "TOKEN=secret\n")           # untracked
                sandbox.write(repo, "app.py", "edited, not part of the merge\n")
                f = self.get(repo, "merge")
                self.run_option(repo, f, "finish")
                self.assertEqual(self.g(repo, "status", "--porcelain"), "M app.py\n?? .env")
                self.assertNotIn("merge", self.ids(repo))

    def test_unstage_file_called_star_leaves_the_rest_staged(self):
        repo = self.make("clean")
        sandbox.write(repo, "*", "x")
        sandbox.write(repo, "wanted.txt", "x")
        self.g(repo, "add", "--", ":(literal)*", "wanted.txt")
        f = self.get(repo, "staged")
        cmd = f.options[0].steps[0].cmd
        self.assertIn("':(literal)*'", cmd)
        self.g(repo, "restore", "--staged", "--", ":(literal)*")
        self.assertEqual(self.g(repo, "diff", "--cached", "--name-only"), "wanted.txt")

    def test_ordinary_names_are_left_alone(self):
        repo = self.make("clean")
        sandbox.write(repo, "my notes.txt", "x")
        self.g(repo, "add", "--", "my notes.txt")
        self.assertEqual(self.get(repo, "staged").options[0].steps[0].cmd, "git restore --staged -- 'my notes.txt'")


class NamesLikeOptions(helpers.SandboxCase):
    """`git branch` refuses a name that starts with "-", but a server or .git/config can still have one."""

    def on_branch(self, name):
        repo = self.make("clean")
        self.g(repo, "update-ref", "refs/heads/" + name, "HEAD")
        self.g(repo, "symbolic-ref", "HEAD", "refs/heads/" + name)
        sandbox.commit(repo, "t.py", "t\n", "Topic")
        return repo

    def with_remote(self, scenario):
        repo = self.make(scenario)
        self.g(repo, "remote", "rename", "--", "origin", "--mirror")
        return repo

    def test_push_branch(self):
        repo = self.on_branch("--all")
        self.g(repo, "branch", "private")
        self.run_option(repo, self.get(repo, "no-upstream"), "push")
        heads = self.g(repo, "ls-remote", "origin")
        self.assertIn("refs/heads/--all", heads)
        self.assertNotIn("private", heads)

    def test_switch_back_to_branch(self):
        repo = self.on_branch("--detach")
        self.g(repo, "checkout", "-q", "--detach", "HEAD~1")
        self.run_option(repo, self.get(repo, "detached-head"), "back")
        self.assertEqual(self.g(repo, "symbolic-ref", "HEAD"), "refs/heads/--detach")

    def test_push_to_remote(self):
        repo = self.with_remote("clean")
        self.g(repo, "switch", "-q", "-c", "topic")
        self.g(repo, "branch", "private")
        self.run_option(repo, self.get(repo, "no-upstream"), "push")
        heads = self.g(repo, "ls-remote", "--", "--mirror")
        self.assertIn("refs/heads/topic", heads)
        self.assertNotIn("private", heads)

    def test_move_commits_off_main(self):
        repo = self.with_remote("wrong-branch")
        self.run_option(repo, self.get(repo, "commits-on-main"), "move")
        self.assertEqual(self.g(repo, "rev-parse", "main"), self.g(repo, "rev-parse", "refs/remotes/--mirror/main"))

    def test_rewritten_after_push(self):
        for key in ("force", "server"):
            with self.subTest(key):
                repo = self.with_remote("rewritten-after-push")
                self.run_option(repo, self.get(repo, "rewritten-after-push"), key)
                self.assertEqual(self.g(repo, "rev-parse", "HEAD"),
                                 self.g(repo, "rev-parse", "refs/remotes/--mirror/feature"))
                self.assertNotIn("rewritten-after-push", self.ids(repo))

    def test_plus_does_not_force_push_another_branch(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "topic")
        sandbox.commit(repo, "a.py", "a\n", "Teammate's work")
        self.g(repo, "push", "-q", "origin", "topic")
        theirs = self.g(repo, "rev-parse", "HEAD")
        self.g(repo, "reset", "-q", "--hard", "HEAD~1")
        self.g(repo, "switch", "-q", "-c", "+topic")
        sandbox.commit(repo, "b.py", "b\n", "Mine")
        self.run_option(repo, self.get(repo, "no-upstream"), "push")
        heads = self.g(repo, "ls-remote", "origin")
        self.assertIn(theirs + "\trefs/heads/topic", heads)
        self.assertIn("refs/heads/+topic", heads)
        # and once more for the push that does force, but only its own branch
        self.g(repo, "commit", "-q", "--amend", "-m", "Mine, better")
        self.run_option(repo, self.get(repo, "rewritten-after-push"), "force")
        heads = self.g(repo, "ls-remote", "origin")
        self.assertIn(theirs + "\trefs/heads/topic", heads)
        self.assertIn(self.g(repo, "rev-parse", "HEAD") + "\trefs/heads/+topic", heads)

    def test_ordinary_names_get_no_dashes(self):
        repo = self.make("clean")
        self.g(repo, "switch", "-q", "-c", "topic")
        self.assertEqual(self.get(repo, "no-upstream").options[0].steps[0].cmd,
                         "git push -u %s %s" % (q("origin"), q("topic")))


if __name__ == "__main__":
    unittest.main()
