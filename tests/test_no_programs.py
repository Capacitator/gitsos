"""gitsos only looks. Programs named in .git/config (think of an unpacked zip) must not start."""
import os
import stat
import unittest

import helpers
from gitsos import sandbox
from gitsos.render import render_text
from gitsos.repo import Repo


@unittest.skipIf(os.name == "nt", "uses a shell script as the planted program")
class NoPrograms(helpers.SandboxCase):
    def plant(self, repo, name):
        marker = os.path.join(self.dest, name + "-ran")
        script = os.path.join(self.dest, name + ".sh")
        with open(script, "w") as f:
            f.write("#!/bin/sh\ntouch '%s'\n" % marker)
        os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR)
        return script, marker

    def look(self, repo):
        r = Repo(repo)
        render_text(r, self.findings(repo, deep=True))

    def test_fsmonitor_program_is_not_started(self):
        repo = self.make("staged-mistake")
        script, marker = self.plant(repo, "fsmonitor")
        self.g(repo, "config", "core.fsmonitor", script)
        self.look(repo)
        self.assertFalse(os.path.exists(marker))

    def test_diff_programs_are_not_started(self):
        # these two read the contents of commits
        for name in ("squash-merged", "squash-merged-pr", "rewritten-after-push"):
            with self.subTest(name):
                repo = self.make(name)
                script, marker = self.plant(repo, "diff")
                for key in ("core.fsmonitor", "diff.external", "diff.x.command", "diff.x.textconv"):
                    self.g(repo, "config", key, script)
                sandbox.write(repo, ".git/info/attributes", "* diff=x\n")
                self.look(repo)
                self.assertFalse(os.path.exists(marker))

    def test_gpg_program_is_not_started(self):
        repo = self.make("clean")
        script, marker = self.plant(repo, "gpg")
        body = ("tree %s\nparent %s\nauthor a <a@b.c> 1700000000 +0000\ncommitter a <a@b.c> 1700000000 +0000\n"
                "gpgsig -----BEGIN PGP SIGNATURE-----\n \n abcd\n -----END PGP SIGNATURE-----\n\nSigned commit\n"
                % (self.g(repo, "rev-parse", "HEAD^{tree}"), self.g(repo, "rev-parse", "HEAD")))
        path = os.path.join(self.dest, "commit.txt")
        with open(path, "w") as f:
            f.write(body)
        self.g(repo, "update-ref", "HEAD", self.g(repo, "hash-object", "-t", "commit", "-w", path))
        self.g(repo, "config", "gpg.program", script)
        self.g(repo, "config", "log.showSignature", "true")
        self.look(repo)
        self.assertFalse(os.path.exists(marker))


if __name__ == "__main__":
    unittest.main()
