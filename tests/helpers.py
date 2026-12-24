import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gitsos import sandbox  # noqa: E402
from gitsos.detect import diagnose  # noqa: E402
from gitsos.repo import Repo  # noqa: E402


class SandboxCase(unittest.TestCase):
    """Builds real repositories in temp folders and cleans up afterwards."""

    def make(self, name, **kw):
        d = tempfile.mkdtemp(prefix="gitsos-test-")
        self.addCleanup(shutil.rmtree, d, True)
        self.dest = d
        return sandbox.build(name, d)

    def findings(self, repo, **kw):
        return diagnose(Repo(repo), **kw)

    def ids(self, repo, **kw):
        return [f.id for f in self.findings(repo, **kw)]

    def get(self, repo, fid, **kw):
        for f in self.findings(repo, **kw):
            if f.id == fid:
                return f
        self.fail("finding %r not reported; got %r" % (fid, self.ids(repo, **kw)))

    def run_option(self, repo, finding, key):
        """Run every command of one suggested option exactly as printed."""
        opt = next(o for o in finding.options if o.key == key)
        for step in opt.steps:
            if step.cmd:
                env = dict(os.environ, **sandbox.IDENT)
                if os.name == "nt":
                    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", step.cmd]
                else:
                    cmd = ["/bin/sh", "-c", step.cmd]
                p = subprocess.run(cmd, cwd=repo, env=env, capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, "%s failed: %s" % (step.cmd, p.stderr))

    def g(self, repo, *args):
        return sandbox.git(repo, *args).stdout.strip()


def symlink(target, link):
    """os.symlink, but skip the test on a machine where that is not allowed (Windows without the permission)."""
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as exc:
        raise unittest.SkipTest("cannot create symlinks here: %s" % exc)
