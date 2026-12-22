"""File names and commit messages are untrusted: they must not change what a command does."""
import os
import shlex
import unittest
from unittest import mock

import helpers
from gitsos import sandbox
from gitsos.detect import q
from gitsos.render import render_text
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


if __name__ == "__main__":
    unittest.main()
