"""gitsos only looks. Programs named in .git/config (think of an unpacked zip) must not start."""
import os
import stat
import unittest
from unittest import mock

import helpers
from gitsos import git, sandbox
from gitsos.git import Refused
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

    def age(self, repo):
        """Another date on every file, so that git has to read them again."""
        for name in os.listdir(repo):
            if os.path.isfile(os.path.join(repo, name)):
                os.utime(os.path.join(repo, name), (1000000000, 1000000000))

    def bytes_of(self, repo, name):
        with open(os.path.join(repo, name), "rb") as f:
            return f.read()

    def look(self, repo):
        git.no_filters.cache_clear()
        r = Repo(repo)
        render_text(r, self.findings(repo, deep=True))

    def test_fsmonitor_program_is_not_started(self):
        repo = self.make("staged-mistake")
        script, marker = self.plant(repo, "fsmonitor")
        self.g(repo, "config", "core.fsmonitor", script)
        self.look(repo)
        self.assertFalse(os.path.exists(marker))

    def test_filter_program_of_the_repository_is_not_started(self):
        for name in ("merge-conflict", "staged-mistake"):
            for key in ("clean", "process"):
                with self.subTest(name, key=key):
                    repo = self.make(name)
                    script, marker = self.plant(repo, "filter")
                    self.g(repo, "config", "filter.a.C.%s" % key, script)
                    self.g(repo, "config", "filter.a.C.required", "true")
                    sandbox.write(repo, ".git/info/attributes", "*.py filter=a.C\napp.py filter=a\n")
                    self.g(repo, "config", "filter.a.%s" % key, script)
                    self.age(repo)
                    self.look(repo)
                    self.assertFalse(os.path.exists(marker))

    def test_filter_with_a_name_that_is_not_text(self):
        repo = self.make("clean")
        with open(os.path.join(repo, ".git", "config"), "ab") as f:
            f.write(b'[filter "\xff"]\n\tclean = cat\n')
        with self.assertRaises(Refused):
            self.look(repo)

    def test_filter_that_cannot_be_switched_off(self):
        repo = self.make("clean")
        self.g(repo, "config", "filter.a=b.clean", "cat")
        with self.assertRaises(Refused):
            self.look(repo)

    def test_filters_of_the_user_stay_on(self):
        repo = self.make("clean")
        home = os.path.join(self.dest, ".gitconfig")
        with mock.patch.dict(git.ENV, GIT_CONFIG_GLOBAL=home, HOME=self.dest):
            for args in (("--file", home), ("--local",)):
                self.g(repo, "config", *args, "filter.lfs.clean", "git-lfs clean -- %f")
            git.no_filters.cache_clear()
            self.assertEqual(git.no_filters(repo), ())
            self.g(repo, "config", "filter.lfs.clean", "other")
            git.no_filters.cache_clear()
            self.assertIn("filter.lfs.clean=", git.no_filters(repo))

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

    def test_hook_is_not_started_and_the_index_stays(self):
        repo = self.make("merge-conflict")
        _, marker = self.plant(repo, "hook")
        os.replace(os.path.join(self.dest, "hook.sh"), os.path.join(repo, ".git", "hooks", "post-index-change"))
        self.age(repo)
        index = self.bytes_of(repo, ".git/index")
        self.look(repo)
        self.assertEqual(self.bytes_of(repo, ".git/index"), index)
        self.assertFalse(os.path.exists(marker))

    def test_program_of_a_submodule_is_not_started(self):
        repo, lib = self.make("clean"), self.make("clean")
        self.g(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", lib, "lib")
        self.g(repo, "commit", "-qam", "Add lib")
        sub = os.path.join(repo, "lib")
        script, marker = self.plant(repo, "sub")
        self.g(sub, "config", "filter.x.clean", script)
        sandbox.write(repo, ".git/modules/lib/info/attributes", "* filter=x\n")
        self.age(sub)
        self.look(repo)
        self.assertFalse(os.path.exists(marker))


if __name__ == "__main__":
    unittest.main()
