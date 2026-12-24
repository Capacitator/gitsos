# gitsos

**English** · [Español](https://github.com/Capacitator/gitsos/blob/main/docs/README.es.md)

**Stuck in git? Run `gitsos`. It reads your repo, says what happened in plain words, and gives you the commands.**

![gitsos after a bad git reset --hard](https://raw.githubusercontent.com/Capacitator/gitsos/main/docs/demo-lost-commits.svg)

You ran `git reset --hard`, deleted a branch, or got dropped into a half-finished rebase, and now you are
searching Stack Overflow for the right incantation. The usual answers say "if A do X, but if B do Y" and
leave you to work out which one you are in. `gitsos` looks at the repository and works that out for you.

```bash
pipx install git+https://github.com/Capacitator/gitsos
cd my-broken-repo
gitsos
```

It also works as `git sos`, and from a clone without installing: `python3 -m gitsos /path/to/my-broken-repo`.

- **On Windows**, paste suggested commands into PowerShell, not cmd.exe or Git Bash. On macOS and Linux, use a POSIX shell.
- **Read-only.** It never changes your repo, not even the index. It prints commands; you decide what to run.
  A test checks that no file in `.git` changes, and the code can only call a whitelist of read-only git commands.
- **Plain Python 3.9+, no dependencies, no network, no AI, no account.** Works offline.
- **Every suggestion is labelled** `[safe]`, `[rewrites history]` or `[can lose uncommitted work]`.
- **Every suggested command is tested.** The test suite builds 15 broken repositories, pastes the suggested
  commands exactly as printed, and checks with plain git that the problem is gone and nothing was lost.

## Try it without risking anything

```bash
gitsos --sandbox list
gitsos --sandbox rebase-conflict
```

That creates a throwaway repo in a temp folder in the state you asked for and runs gitsos on it.
To try the suggested commands, first go to that folder: the output starts with the `cd` you need.

![gitsos in the middle of a rebase](https://raw.githubusercontent.com/Capacitator/gitsos/main/docs/demo-rebase.svg)

Both pictures are real output (made by `tools/make_demo.py`), not mock-ups.

## What it recognises

| You are... | gitsos tells you |
|---|---|
| in the middle of a **rebase, merge, cherry-pick, revert, am or bisect** | which step, which files conflict, how to finish, skip or abort. In a rebase it warns that *ours* and *theirs* are swapped. |
| stuck after a **`git stash pop` that conflicted** | that the stash is still there, how to resolve or undo it, and when to drop the stash |
| holding **conflicted files, with no merge or rebase in sight** (`merge --squash`, `cherry-pick -n`) | where that comes from, how to resolve it or give up |
| holding **commits that no branch points to** (after `reset --hard`, a deleted branch, a switch away from a detached HEAD) | the commit, when you had it, and a one-line command that puts it on a branch |
| on a **detached HEAD** | whether you have unsaved commits there, and how to keep or leave them |
| **diverged** from the server (push rejected) | why not to force-push, and the two safe ways out |
| **behind** the server | the one command that cannot create a conflict |
| made **commits on `main`** that belong on a feature branch | how to move them and put `main` back, keeping uncommitted edits |
| blocked by a stale **`.git/index.lock`** | what it is and when it is safe to delete |
| **just ran** commit, amend, merge, pull, rebase or switch | how to undo exactly that |
| staged files by mistake / branch never pushed | one-line tips |
| (`--deep`) dropped a **stash** | the commit to apply to get it back |

Details and the rules behind each: [docs/WHAT-IT-CHECKS.md](https://github.com/Capacitator/gitsos/blob/main/docs/WHAT-IT-CHECKS.md).

## Does this already exist?

Partly, and these are good tools: [ugit](https://github.com/Bhupesh-V/ugit) (Bash + fzf, 1.5k stars) undoes
your *last git command*, [gitjk](https://github.com/mapmeld/gitjk) does something similar, and
[Oh Shit, Git!?!](https://ohshitgit.com) is the best cheat sheet. gitsos is different in one way: it starts from
the **state of the repository** rather than from your last command. That is what you need when you are in a
conflict, a detached HEAD or a diverged branch, where the "last command" is not the problem. The evidence trail
(Stack Overflow views, HN threads, neighbours' star counts and weaknesses) is in [docs/EVIDENCE.md](https://github.com/Capacitator/gitsos/blob/main/docs/EVIDENCE.md).

## Measured on real repositories

Run on 182 git repositories of one developer's laptop (clones, work in progress, scratch folders), 21 Dec 2026:

| Result | Repos |
|---|---:|
| `STUCK` (half-finished operation, lock file) | 0 |
| `CAREFUL` (unreferenced commits) | 1 |
| `TIP` | 62 (32 "you just made a commit, undo with...", 30 "this branch is not pushed yet") |
| time per repo | median 0.45 s, slowest 2.4 s |

The one `CAREFUL` result was a real commit on a deleted branch (probably after a squash merge). That is the
main known false-alarm class: gitsos now hides branches whose whole change is already in `main`, but a squash that
was edited on the way in can still look like lost work. Tips such as "you just made a commit, here is how to undo it"
are intentionally shown for any commit from the last 24 hours that is not pushed.

## Limits (read these)

- It cannot recover what git no longer has: uncommitted edits destroyed by `git checkout .` or
  `git reset --hard`, or commits older than git's reflog expiry (30 days for unreachable commits by default).
- Heuristics can be wrong. It hides unreachable commits that look like the old copy of an amended or rebased
  commit (for example the same subject and author date, or the same subject and parent). Use `--include-copies` to see them.
- It looks at one repository and its HEAD reflog. Submodules, worktrees with unusual layouts, and very large
  monorepos are not tested yet.
- English only for now. Needs git 2.23+ (`git switch`).

## Usage

```text
gitsos [path]            diagnose the repository containing path (default: here)
  --deep                 also look for dropped stashes (runs git fsck; slower on big repos)
  --days N               how far back to look for lost commits (default 30)
  --include-copies       also show old copies left by amend/rebase
  --json                 machine-readable findings (fields: docs/JSON.md)
  --color auto|always|never
  --sandbox NAME|list    build a throwaway broken repo to practise on
```

Exit code: `0` fine, `1` something is `STUCK`, `2` not a repo / git missing.

## Contributing

Stuck in a situation gitsos does not know? That is the best bug report there is, see
[CONTRIBUTING.md](https://github.com/Capacitator/gitsos/blob/main/CONTRIBUTING.md) and the [good first issues](https://github.com/Capacitator/gitsos/blob/main/docs/GOOD-FIRST-ISSUES.md). MIT licensed.
