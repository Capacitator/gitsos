"""The only place that talks to git. Everything here is read-only."""
from __future__ import annotations

import functools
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
    "rev-parse", "symbolic-ref", "status", "rev-list", "reflog", "log", "ls-files", "diff",
    "merge-base", "remote", "stash", "branch", "fsck", "show", "cat-file", "for-each-ref", "config",
}


# .git/config can name programs that git starts by itself, even for a plain `git status`
# or `git log`. Looking at a repository must not run them.
# diff.autoRefreshIndex: GIT_OPTIONAL_LOCKS does not stop `git diff` from writing the index (and then git runs a hook).
NO_PROGRAMS = ("-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-c", "diff.autoRefreshIndex=false")


class GitMissing(Exception):
    pass


class Refused(Exception):
    pass


@functools.lru_cache(maxsize=None)
def no_filters(cwd):
    """Options that switch off the filter programs (filter.<name>.clean) that this repository itself brings along.
    `git status` starts one to compare a file whose date has changed. Those in the user's own settings, such as the
    ones of Git LFS, stay on."""
    found = []
    for scope in ([], ["--global"], ["--system"]):
        out = run(cwd, "config", "--get-regexp", "--null", "--includes", *scope, r"^filter\.")[1]
        found.append(dict(e.partition("\n")[::2] for e in out.split("\0") if e))
        if not found[0]:
            return ()
    here, *own = found
    opts = []
    for name in sorted({key[len("filter."):].rpartition(".")[0] for key, value in here.items()
                        if value not in [o.get(key) for o in own]}):
        if "=" in name or "\ufffd" in name:  # `git -c` cannot name it, or we cannot because it is not UTF-8
            raise Refused("this repository has its own filter program with a strange name ('%s'), and git would start it.\n"
                          "Look at .git/config before you run git here." % name)
        opts += ["-c", "filter.%s.clean=" % name, "-c", "filter.%s.process=" % name, "-c", "filter.%s.required=false" % name]
    return tuple(opts)


def command(cwd, args):
    if args[0] not in READ_ONLY_COMMANDS or args[0] == "config" and not args[1].startswith("--get"):
        raise ValueError("gitsos only runs read-only git commands, not %r" % (args[0],))
    return ["git", *NO_PROGRAMS, *(no_filters(cwd) if args[0] in ("status", "diff") else ()), *args]


def run(cwd, *args, stdin=""):
    """Run `git <args>` in cwd; return (returncode, stdout, stderr)."""
    try:
        p = subprocess.run(
            command(cwd, args), cwd=cwd, env=ENV, capture_output=True, input=stdin,
            encoding="utf-8" if os.name == "nt" else None, text=True, errors="replace"
        )
    except FileNotFoundError:
        raise GitMissing("git is not installed or not on PATH")
    return p.returncode, p.stdout, p.stderr


def run_raw(cwd, *args):
    """Like run(), but returns (returncode, stdout as bytes). For comparing file contents, where decoding would
    make different bytes look the same."""
    try:
        p = subprocess.run(command(cwd, args), cwd=cwd, env=ENV, capture_output=True)
    except FileNotFoundError:
        raise GitMissing("git is not installed or not on PATH")
    return p.returncode, p.stdout
