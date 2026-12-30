"""Builds small throwaway repositories in specific broken states.

Used by `gitsos --sandbox NAME` (so you can try the tool without risking your own work),
by the tests (every scenario is a real git repository) and by tools/make_demo.py.
"""
from __future__ import annotations

import os
import subprocess

IDENT = {
    "GIT_AUTHOR_NAME": "Demo User", "GIT_AUTHOR_EMAIL": "demo@example.com",
    "GIT_COMMITTER_NAME": "Demo User", "GIT_COMMITTER_EMAIL": "demo@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, "GIT_EDITOR": "true",
    "LC_ALL": "C",
}


def git(cwd, *args, check=True):
    env = dict(os.environ, **IDENT)
    p = subprocess.run(["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false",
                        "-c", "advice.detachedHead=false", *args],
                       cwd=cwd, env=env, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), p.stderr.strip()))
    return p


def write(repo, name, text):
    with open(os.path.join(repo, name), "w") as f:
        f.write(text)


def commit(repo, name, text, msg):
    write(repo, name, text)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", msg)


def base(dest):
    """origin (bare) + a clone called 'myproject' with 3 pushed commits. Returns (repo, origin)."""
    origin = os.path.join(dest, "origin.git")
    repo = os.path.join(dest, "myproject")
    os.makedirs(repo)
    git(dest, "init", "-q", "--bare", origin)
    git(repo, "init", "-q")
    for d in (origin, repo):  # git before 2.28 does not know init.defaultBranch
        git(d, "symbolic-ref", "HEAD", "refs/heads/main")
    git(repo, "remote", "add", "origin", origin)
    commit(repo, "app.py", "def greet():\n    return 'hello'\n", "Add app skeleton")
    commit(repo, "login.py", "def login(user):\n    return True\n", "Add login form")
    commit(repo, "test_app.py", "def test_greet():\n    assert True\n", "Add tests")
    git(repo, "push", "-q", "-u", "origin", "main")
    return repo, origin


def other_clone(dest, origin, name="teammate"):
    p = os.path.join(dest, name)
    git(dest, "clone", "-q", origin, p)
    return p


def clean(dest):
    return base(dest)[0]


def wrong_branch(dest):
    repo, _ = base(dest)
    commit(repo, "theme.py", "DARK = True\n", "Add dark mode")
    commit(repo, "nav.py", "NAV = ['home']\n", "Fix navbar typo")
    return repo


def reset_hard(dest):
    repo, _ = base(dest)
    commit(repo, "search.py", "def search(q):\n    return []\n", "Add search")
    commit(repo, "filters.py", "FILTERS = []\n", "Add filters")
    git(repo, "reset", "-q", "--hard", "HEAD~2")
    return repo


def deleted_branch(dest):
    repo, _ = base(dest)
    git(repo, "switch", "-q", "-c", "payments")
    commit(repo, "pay.py", "def pay():\n    pass\n", "Start payments")
    commit(repo, "refund.py", "def refund():\n    pass\n", "Add refunds")
    git(repo, "switch", "-q", "main")
    git(repo, "branch", "-D", "payments")
    return repo


def squash_merged(dest):
    repo, _ = base(dest)
    git(repo, "switch", "-q", "-c", "search")
    commit(repo, "search.py", "RESULTS = []\n", "Start search")
    commit(repo, "search.py", "RESULTS = ['hello']\n", "Return a result")
    git(repo, "switch", "-q", "main")
    commit(repo, "about.txt", "Example project\n", "Describe the project")
    git(repo, "merge", "--squash", "search")
    git(repo, "commit", "-q", "-m", "Add search feature")
    git(repo, "branch", "-D", "search")
    return repo


def squash_merged_pr(dest):
    repo, origin = base(dest)
    git(repo, "switch", "-q", "-c", "payments")
    commit(repo, "pay.py", "def pay():\n    pass\n", "Start payments")
    commit(repo, "app.py", "def greet():\n    return 'hello, please pay'\n", "Ask for money")
    git(repo, "push", "-q", "-u", "origin", "payments")
    # what the "Squash and merge" + "Delete branch" buttons do on the server
    mate = other_clone(dest, origin)
    commit(mate, "docs.md", "# docs\n", "Add docs")
    git(mate, "merge", "-q", "--squash", "origin/payments")
    git(mate, "commit", "-q", "-m", "Add payments (#1)")
    git(mate, "push", "-q", "origin", "main", ":payments")
    git(repo, "switch", "-q", "main")
    git(repo, "pull", "-q", "--ff-only", "--prune")
    git(repo, "branch", "-D", "payments")
    return repo


def detached_work(dest):
    repo, _ = base(dest)
    git(repo, "checkout", "-q", "HEAD~1")
    commit(repo, "cache.py", "CACHE = {}\n", "Experiment with caching")
    return repo


def merge_conflict(dest):
    repo, _ = base(dest)
    git(repo, "switch", "-q", "-c", "feature")
    commit(repo, "app.py", "def greet():\n    return 'hi from feature'\n", "Change greeting on feature")
    git(repo, "switch", "-q", "main")
    commit(repo, "app.py", "def greet():\n    return 'hello from main'\n", "Change greeting on main")
    git(repo, "merge", "feature", check=False)
    return repo


def modify_delete(dest):
    repo, _ = base(dest)
    git(repo, "switch", "-q", "-c", "feature")
    commit(repo, "app.py", "def greet():\n    return 'hi'\n", "Change greeting")
    git(repo, "switch", "-q", "main")
    git(repo, "rm", "app.py")
    git(repo, "commit", "-q", "-m", "Remove greeting")
    git(repo, "merge", "feature", check=False)
    return repo


def rebase_conflict(dest):
    repo, _ = base(dest)
    git(repo, "switch", "-q", "-c", "feature")
    commit(repo, "extra.py", "X = 1\n", "Add extra module")
    commit(repo, "app.py", "def greet():\n    return 'hi from feature'\n", "Change greeting on feature")
    git(repo, "switch", "-q", "main")
    commit(repo, "app.py", "def greet():\n    return 'hello from main'\n", "Change greeting on main")
    git(repo, "push", "-q")
    git(repo, "switch", "-q", "feature")
    git(repo, "rebase", "main", check=False)
    return repo


def cherry_pick_conflict(dest):
    repo, _ = base(dest)
    git(repo, "switch", "-q", "-c", "hotfix")
    commit(repo, "app.py", "def greet():\n    return 'hotfix'\n", "Hotfix greeting")
    git(repo, "switch", "-q", "main")
    commit(repo, "app.py", "def greet():\n    return 'hello from main'\n", "Change greeting on main")
    git(repo, "cherry-pick", "hotfix", check=False)
    return repo


def diverged(dest):
    repo, origin = base(dest)
    mate = other_clone(dest, origin)
    commit(mate, "docs.md", "# docs\n", "Add docs")
    git(mate, "push", "-q")
    commit(repo, "utils.py", "def helper():\n    pass\n", "Add helper")
    git(repo, "fetch", "-q")
    return repo


def behind(dest):
    repo, origin = base(dest)
    mate = other_clone(dest, origin)
    commit(mate, "docs.md", "# docs\n", "Add docs")
    commit(mate, "faq.md", "# faq\n", "Add FAQ")
    git(mate, "push", "-q")
    git(repo, "fetch", "-q")
    return repo


def lock_file(dest):
    repo, _ = base(dest)
    write(os.path.join(repo, ".git"), "index.lock", "")
    return repo


def amended(dest):
    repo, _ = base(dest)
    commit(repo, "notes.txt", "todo\n", "Add notes")
    git(repo, "commit", "-q", "--amend", "-m", "Add notes file (fixed typo)")
    return repo


def rewritten_after_push(dest):
    repo, _ = base(dest)
    git(repo, "switch", "-q", "-c", "feature")
    commit(repo, "search.py", "def search(q):\n    return []\n", "Add search")
    git(repo, "push", "-q", "-u", "origin", "feature")
    write(repo, "search.py", "def search(q):\n    return [q]\n")
    git(repo, "commit", "-q", "-a", "--amend", "--no-edit")
    return repo


def dropped_stash(dest):
    repo, _ = base(dest)
    write(repo, "app.py", "def greet():\n    return 'half-finished idea'\n")
    git(repo, "stash", "push", "-q", "-m", "half-finished idea")
    git(repo, "stash", "drop", "-q")
    return repo


def stash_conflict(dest):
    repo, _ = base(dest)
    write(repo, "app.py", "def greet():\n    return 'hi from the stash'\n")
    write(repo, "login.py", "def login(user):\n    return user == 'demo'\n")
    git(repo, "stash", "push", "-q")
    commit(repo, "app.py", "def greet():\n    return 'hello from main'\n", "Change greeting on main")
    git(repo, "stash", "pop", check=False)
    return repo


def squash_conflict(dest):
    repo, _ = base(dest)
    git(repo, "switch", "-q", "-c", "feature")
    commit(repo, "app.py", "def greet():\n    return 'hi from feature'\n", "Change greeting on feature")
    commit(repo, "nav.py", "NAV = ['home']\n", "Add navbar")
    git(repo, "switch", "-q", "main")
    commit(repo, "app.py", "def greet():\n    return 'hello from main'\n", "Change greeting on main")
    git(repo, "merge", "--squash", "feature", check=False)
    return repo


def bisecting(dest):
    repo, _ = base(dest)
    git(repo, "bisect", "start")
    git(repo, "bisect", "bad")
    git(repo, "bisect", "good", "HEAD~2")
    return repo


def staged_mistake(dest):
    repo, _ = base(dest)
    write(repo, "secrets.env", "TOKEN=not-a-real-token\n")
    write(repo, "notes.txt", "scratch\n")
    git(repo, "add", "secrets.env", "notes.txt")
    return repo


SCENARIOS = {
    "clean": clean, "wrong-branch": wrong_branch, "reset-hard": reset_hard,
    "deleted-branch": deleted_branch, "squash-merged": squash_merged,
    "detached-work": detached_work,
    "merge-conflict": merge_conflict, "modify-delete": modify_delete, "rebase-conflict": rebase_conflict,
    "cherry-pick-conflict": cherry_pick_conflict, "diverged": diverged, "behind": behind,
    "rewritten-after-push": rewritten_after_push,
    "lock-file": lock_file, "amended": amended, "dropped-stash": dropped_stash,
    "stash-conflict": stash_conflict, "squash-conflict": squash_conflict,
    "bisect": bisecting, "staged-mistake": staged_mistake,
    "squash-merged-pr": squash_merged_pr,
}

DESCRIPTIONS = {
    "clean": "nothing wrong",
    "wrong-branch": "two commits made on main that you meant for a feature branch",
    "reset-hard": "ran `git reset --hard HEAD~2` and lost two commits",
    "deleted-branch": "deleted a branch with unmerged work (git branch -D)",
    "squash-merged": "deleted a branch after its changes were squash-merged",
    "detached-work": "committed while on a detached HEAD",
    "merge-conflict": "a merge stopped on a conflict",
    "modify-delete": "a merge where one branch deleted a file and the other edited it",
    "rebase-conflict": "a rebase stopped on a conflict",
    "cherry-pick-conflict": "a cherry-pick stopped on a conflict",
    "diverged": "you and the server both have new commits (push rejected)",
    "behind": "the server has commits you do not have yet",
    "rewritten-after-push": "amended a commit that was already pushed (push rejected)",
    "lock-file": "leftover .git/index.lock blocks every command",
    "amended": "just ran `git commit --amend` and want it back",
    "dropped-stash": "dropped a stash (use --deep to find it)",
    "stash-conflict": "`git stash pop` stopped on a conflict",
    "squash-conflict": "`git merge --squash` stopped on a conflict",
    "bisect": "stuck in the middle of git bisect",
    "staged-mistake": "git added files you did not mean to commit",
    "squash-merged-pr": "a pull request was squash-merged and its branch deleted (nothing is lost)",
}
assert set(SCENARIOS) == set(DESCRIPTIONS)


def build(name: str, dest: str) -> str:
    """Create scenario `name` inside the (existing, empty) folder dest; return the repo path."""
    return SCENARIOS[name](dest)
