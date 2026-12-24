"""How the command line behaves next to pipes, Ctrl-C and terminals without colour."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from gitsos import cli, sandbox

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class CommandLine(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(prefix="gitsos-test-")
        self.addCleanup(d.cleanup)
        self.d = sandbox.build("rebase-conflict", d.name)

    def test_reader_that_stops_early(self):
        for buffered in ("", "1"):
            p = subprocess.Popen([sys.executable, "-m", "gitsos", self.d], cwd=ROOT, env=dict(os.environ, PYTHONUNBUFFERED=buffered),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            p.stdout.close()  # like `| head`, but surely before the first write
            self.assertEqual((p.stderr.read(), p.wait()), (b"", 1))
            p.stderr.close()

    def test_ctrl_c(self):
        with mock.patch("gitsos.cli.diagnose", side_effect=KeyboardInterrupt), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli.main([self.d]), 130)
        self.assertEqual(err.getvalue(), "\ngitsos: stopped\n")

    def test_colour_only_where_it_shows(self):
        for tty, name, windows, no_color, want in ((True, "posix", None, "", True), (True, "posix", None, "1", False), (False, "posix", None, "", False),
                                                   (True, "nt", True, "", True), (True, "nt", False, "", False)):
            with self.subTest(tty=tty, name=name, windows=windows, no_color=no_color), mock.patch.dict(os.environ, NO_COLOR=no_color, TERM="xterm"), \
                    mock.patch.object(cli.sys, "stdout", mock.Mock(isatty=lambda: tty)), mock.patch.object(cli.os, "name", name), \
                    mock.patch.object(cli, "_windows_colour", lambda: windows):
                self.assertEqual(cli._colour("auto"), want)

    def test_always_asks_an_old_windows_console_for_colour(self):
        with mock.patch.object(cli.os, "name", "nt"), mock.patch.object(cli, "_windows_colour", return_value=False) as asked:
            self.assertTrue(cli._colour("always"))
            self.assertFalse(cli._colour("never"))
        asked.assert_called_once_with()

    def test_list_for_a_reader_that_stops_early(self):
        p = subprocess.Popen([sys.executable, "-m", "gitsos", "--sandbox", "list"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p.stdout.close()
        self.assertEqual((p.stderr.read(), p.wait()), (b"", 0))
        p.stderr.close()

    @unittest.skipUnless(os.path.exists("/dev/full"), "Linux only")
    def test_output_that_goes_nowhere(self):
        run = lambda sh: subprocess.run(["sh", "-c", "exec '%s' -m gitsos '%s' %s" % (sys.executable, self.d, sh)], cwd=ROOT, stderr=subprocess.PIPE)
        self.assertEqual((run(">&-").returncode, run(">&-").stderr), (1, b""))
        full = run(">/dev/full")
        self.assertEqual((full.returncode, full.stderr), (2, b"gitsos: cannot write the output: No space left on device\n"))

    def test_windows_console_without_colour(self):
        self.assertIn(cli._windows_colour(), (True, False))  # must not fail, also not without a console


if __name__ == "__main__":
    unittest.main()
