"""What a user copies from the terminal must be the command and nothing else, and it must run in the right folder."""
import os
import re
import unittest

import helpers
from gitsos import sandbox
from gitsos.detect import q
from gitsos.render import render_text
from gitsos.repo import Repo


class CommandLines(helpers.SandboxCase):
    def test_a_command_line_holds_only_the_command(self):
        """Interactive zsh does not know "# comment": a note on the same line would be run as arguments."""
        for name in ("rebase-conflict", "wrong-branch", "diverged", "stash-conflict", "lock-file", "reset-hard"):
            with self.subTest(name):
                repo = self.make(name)
                fs = self.findings(repo)
                cmds = [s.cmd for f in fs for o in f.options for s in o.steps if s.cmd]
                text = render_text(Repo(repo), fs)
                self.assertEqual(re.findall(r"^ +\$ (.*)$", text, re.M), ["cd " + q(repo)] + cmds)
                self.assertNotRegex(text, r"(?m)^ *git .*#")

    def test_notes_are_not_cut_inside_an_option(self):
        repo = self.make("diverged")
        fs = self.findings(repo)
        fs[0].options[0].steps[0].note = "x" * 60 + " run git switch --no-overwrite-ignore main"
        for width in range(60, 92):
            self.assertRegex(render_text(Repo(repo), fs, width=width), r"[ \n]--no-overwrite-ignore[ \n]")

    def test_no_backup_branch_before_the_first_commit(self):
        repo = self.make("clean")
        self.g(repo, "checkout", "-q", "--orphan", "new")
        sandbox.write(repo, "app.py", "changed again\n")  # staged and then changed: unstaging "can lose"
        fs = self.findings(repo)
        self.assertIn("can lose", render_text(Repo(repo), fs))
        self.assertNotIn("backup-before-sos", render_text(Repo(repo), fs))


class AnotherFolder(helpers.SandboxCase):
    def test_says_where_the_commands_belong(self):
        """`gitsos --sandbox stash-conflict` inside a real project: its `git stash drop` must not hit that project."""
        repo = self.make("stash-conflict")
        mine = self.make("wrong-branch")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(mine)
        text = render_text(Repo(repo), self.findings(repo))
        first = re.search(r"^ +\$ (.*)$", text, re.M).group(1)
        self.assertEqual(first, "cd " + q(repo))
        os.chdir(repo)
        self.assertNotIn("$ cd ", render_text(Repo("."), self.findings(".")))
        self.assertNotIn("$ cd ", render_text(Repo(repo), self.findings(repo)))

    def test_subfolder(self):
        repo = self.make("merge-conflict")
        sub = os.path.join(repo, "it's here")
        os.mkdir(sub)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(repo)
        text = render_text(Repo(sub), self.findings(sub))
        self.assertIn("$ cd " + q(sub) + "\n", text)
        self.assertIn("$ git add -- ../app.py" if os.name != "nt" else "$ git add -- '../app.py'", text)


if __name__ == "__main__":
    unittest.main()
