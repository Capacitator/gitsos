from __future__ import annotations

import argparse
import errno
import os
import sys
import tempfile

from . import __version__
from .detect import diagnose
from .git import GitMissing, Refused
from .render import render_json, render_text
from .repo import NotARepo, Repo
from . import sandbox


def _windows_colour() -> bool:
    """Ask an older Windows console for colour. Without it, it prints the codes themselves."""
    try:
        import ctypes
        kernel, mode = ctypes.windll.kernel32, ctypes.c_ulong()
        out = kernel.GetStdHandle(-11)
        return bool(kernel.GetConsoleMode(out, ctypes.byref(mode)) and kernel.SetConsoleMode(out, mode.value | 4))
    except (ImportError, AttributeError, OSError):
        return False


def _colour(when: str) -> bool:
    if when == "always":
        if os.name == "nt":
            _windows_colour()  # and also print the codes when the output is not a console
        return True
    return when == "auto" and sys.stdout.isatty() and not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb" \
        and (os.name != "nt" or _windows_colour())


def _show(text: str) -> None:
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except OSError as e:
        # `... | head` has seen enough. Without this line, Python complains about it again when it ends.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        if e.errno not in (errno.EPIPE, errno.EINVAL):
            print("gitsos: cannot write the output: %s" % e.strerror, file=sys.stderr)
            raise SystemExit(2)


def main(argv=None) -> int:
    if sys.stdout is None:  # `gitsos >&-`
        sys.stdout = open(os.devnull, "w")
    try:
        return _main(argv)
    except KeyboardInterrupt:
        print("\ngitsos: stopped", file=sys.stderr)
        return 130


def _main(argv) -> int:
    ap = argparse.ArgumentParser(
        prog="gitsos",
        description="Read a git repository's state and say what went wrong and how to fix it. Read-only.",
    )
    ap.add_argument("path", nargs="?", default=".", help="repository folder (default: current folder)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--color", choices=["auto", "always", "never"], default="auto")
    ap.add_argument("--deep", action="store_true",
                    help="also scan the object store for dropped stashes (slower on big repositories)")
    ap.add_argument("--days", type=int, default=30, help="how far back to look for lost commits (default 30)")
    ap.add_argument("--include-copies", action="store_true",
                    help="also list unreachable commits that look like an old version of a commit you still have "
                         "(old copies from rebase/amend; hidden by default)")
    ap.add_argument("--sandbox", metavar="NAME",
                    help="create a throwaway repository in a broken state to try gitsos on; "
                         "use 'list' to see the names")
    ap.add_argument("--version", action="version", version="gitsos " + __version__)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        # Output sent to a file or pipe on Windows is often cp1252, which has no letter for many names. Not "replace":
        # git reads "?" as a wildcard, so a pasted command could then change another file.
        sys.stdout.reconfigure(errors="backslashreplace")

    if a.sandbox:
        if a.sandbox == "list":
            _show("".join("%-20s %s\n" % row for row in sandbox.DESCRIPTIONS.items()))
            return 0
        if a.sandbox not in sandbox.SCENARIOS:
            print("unknown sandbox '%s'; try: gitsos --sandbox list" % a.sandbox, file=sys.stderr)
            return 2
        dest = tempfile.mkdtemp(prefix="gitsos-sandbox-")
        a.path = sandbox.build(a.sandbox, dest)
        _show("Created a throwaway repository: %s\n(it lives in a temp folder; delete it when you are done)\n\n" % a.path)

    color = _colour(a.color)
    try:
        repo = Repo(a.path)
        findings = diagnose(repo, deep=a.deep, max_age_days=a.days, include_copies=a.include_copies)
    except (NotARepo, GitMissing, Refused) as e:
        print("gitsos: %s" % e, file=sys.stderr)
        return 2
    _show(render_json(repo, findings) if a.json else render_text(repo, findings, color=color))
    return 1 if any(f.severity == "stuck" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
