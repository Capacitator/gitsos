"""The only place that talks to git. Everything here is read-only."""
from __future__ import annotations

import os
import subprocess

# GIT_OPTIONAL_LOCKS=0 stops `git status` from refreshing (writing) the index,
# so running gitsos can never change or lock your repository.
# GIT_ALLOW_PROTOCOL="" allows no protocol: in a partial clone (`git clone --filter`) git would otherwise
# download missing files while we look, which writes to .git and starts the programs the remote names.
ENV = dict(
    os.environ,
    LC_ALL="C",
    GIT_OPTIONAL_LOCKS="0",
    GIT_TERMINAL_PROMPT="0",
    GIT_PAGER="cat",
    GIT_ALLOW_PROTOCOL="",
)

READ_ONLY_COMMANDS = {
    "rev-parse", "symbolic-ref", "status", "rev-list", "reflog", "log", "diff",
    "merge-base", "remote", "stash", "branch", "fsck", "show", "cat-file", "for-each-ref",
}


# .git/config can name programs that git starts by itself, even for a plain `git status`
# or `git log`. Looking at a repository must not run them.
# diff.autoRefreshIndex: GIT_OPTIONAL_LOCKS does not stop `git diff` from writing the index (and then git runs a hook).
NO_PROGRAMS = ("-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-c", "diff.autoRefreshIndex=false")


class GitMissing(Exception):
    pass


def run(cwd, *args):
    """Run `git <args>` in cwd; return (returncode, stdout, stderr)."""
    if args and args[0] not in READ_ONLY_COMMANDS:
        raise ValueError("gitsos only runs read-only git commands, not %r" % (args[0],))
    try:
        p = subprocess.run(
            ["git", *NO_PROGRAMS, *args], cwd=cwd, env=ENV, capture_output=True,
            encoding="utf-8" if os.name == "nt" else None, text=True, errors="replace"
        )
    except FileNotFoundError:
        raise GitMissing("git is not installed or not on PATH")
    return p.returncode, p.stdout, p.stderr


def run_raw(cwd, *args):
    """Like run(), but returns (returncode, stdout as bytes). For comparing file contents, where decoding would
    make different bytes look the same."""
    if args and args[0] not in READ_ONLY_COMMANDS:
        raise ValueError("gitsos only runs read-only git commands, not %r" % (args[0],))
    try:
        p = subprocess.run(["git", *NO_PROGRAMS, *args], cwd=cwd, env=ENV, capture_output=True)
    except FileNotFoundError:
        raise GitMissing("git is not installed or not on PATH")
    return p.returncode, p.stdout
