# Why gitsos exists (evidence, checked 21 Dec 2026)

All numbers below were fetched on 21 Dec 2026 from the GitHub REST API (unauthenticated),
the Stack Exchange API and HN Algolia. Nothing here is an estimate unless it says so.

## The pain: people get stuck in git states and cannot name them

Stack Overflow, tag `git`, sorted by votes (views are lifetime views):

| Question | Views | Score |
|---|---:|---:|
| How do I undo the most recent local commits in Git? | 16.8 M | 27,253 |
| Reset local repository branch to be just like remote repository HEAD | 7.4 M | 6,013 |
| How do I undo 'git add' before commit? | 6.5 M | 11,630 |
| Undo a Git merge that hasn't been pushed yet | 3.5 M | 4,999 |
| How do I fix a Git detached head? | 2.9 M | 2,205 |
| How can I undo pushed commits using Git? | 2.8 M | 1,663 |
| Undoing a git rebase | 2.4 M | 4,481 |
| Can I delete (or undo) a git commit but keep the changes? | 1.7 M | 2,268 |
| How can I undo git reset --hard HEAD~1? | 1.0 M | 1,717 |

HN front-page stories about the same thing: "Oh shit, git: Getting myself out of bad situations" (1,209 pts, 2017),
"Some bad Git situations and how I got myself out of them" (713 pts, 2016), "Oh Shit, Git?" (464 pts, Jan 2025).
`ksylor/ohshitgit` (the website's repo) has 1,566 stars.

The common thread: the user does not know *which situation they are in*. The answers are
"if A then do X, but if B do Y". A cheat sheet makes the user diagnose themselves. The tool can
read the repo and do the diagnosis.

## Supply: what already exists (stars on 21 Dec 2026)

| Repo | Stars | What it does | Gap |
|---|---:|---|---|
| Bhupesh-V/ugit | 1,510 | Bash+fzf menu of 21 undo recipes, also for a merge with conflicts | you choose the recipe; it does not diagnose; last push Apr 2025 |
| mapmeld/gitjk | 821 | "Undo what you just did" (Node) | needs the last command, not the state; last push Jul 2020 |
| whygit (PyPI, Oct 2026) | not checked | reads the state of the repository, read-only, `--json` | no lost commits, dropped stashes, amended-after-push or commits on `main`; it does know big files and more error messages |
| jesseduffield/lazygit | not checked | git TUI; `z` undoes the last step from the reflog | no diagnosis |
| SethRobertson/GitFixUm | 237 | Long document on fixing mistakes | document, not a tool |
| whatthefoo/ohshitgit | 146 | CLI menu of the ohshitgit recipes (Node) | last push Sep 2018; static menu, user must self-diagnose |
| dinakars777/git-time-machine | 75 | TUI to browse reflog | Rust TUI, shows history, does not diagnose |
| CedricPoint/git-undo, y7823366-oss/git-finds | 0 | brand new (Oct, Dec 2026); both find lost commits, git-undo also handles operations in progress | fixed 12 and 6 of the 30 cases below |
| ksylor/ohshitgit | 1,566 | the website | web page, not a tool |

Search queries tried: `git undo`, `git recover`, `git oops`, `git rescue`, `git mistakes`, `reflog`
(name + description). The first version of this page said that no other tool reads the current state of the repository.
That was wrong: whygit does. Star ceiling of the undo tools: about 1.5 k (ugit, ohshitgit).

## Compared by running them (24 Dec 2026)

30 broken repositories, 16 in states that gitsos has a sandbox for and 14 others, each also with uncommitted edits where
that is possible. "Fixed" means: one printed suggestion, run literally in a fresh copy, reaches the goal that was written
down before. In a conflict, giving up counts too. git 2.43, Linux, one person's judgement.

| Tool | the 16 | the 14 | Total | Suggestions that lost uncommitted edits |
|---|---:|---:|---:|---|
| gitsos `--deep` | 16 | 4 | 20 | 3, all labelled `can lose uncommitted work`; none of the 42 labelled `safe` |
| git-undo 0f4de5a | 8 | 4 | 12 | 3, all labelled destructive |
| ugit 5.9, with the best menu entry picked for it | 7 | 4 | 11 | 2, after a question |
| whygit 9a49c10 | 9 | 2 | 11 | 0 |
| hints of `git status` | 7 | 1 | 8 | 0 |
| git-finds 4bd1696 | 3 | 3 | 6 | 0 |
| gitjk 0.1.14 | 1 | 0 | 1 | 0 |

lazygit's `z` was tried on 12 of them and fixed 4. The run was made before the fixes that it led to (submodule conflicts,
for example). gitsos was worse at: a 120 MB file in a commit (whygit), a file deleted on one side of a merge (`git status`,
whygit), getting a deleted file back (ugit), and commits of a removed worktree (git-undo, git-finds). No tool brought back
files deleted by `git clean` or edits lost by `git checkout`.

## Honest expectations

Realistic outcome is "hundreds of stars if it is genuinely right and well launched", ceiling about the
1.5 k of the neighbours. Not tens of thousands. The advantage over Round 1's niche: the audience is every
git user (students first), not a security niche, and the problem never goes away.

## Ideas considered and rejected

- **Offline `explainshell` CLI** (measured). Demand is huge: `idank/explainshell` 14,396 stars; HN 1,372 / 775 / 329 pts;
  the issue "Command line version" is open since 2013 with 27 reactions, plus 4 more issues asking for CLI/offline.
  But supply already has ~6 tiny offline clones (sheer 4, cmdxray 5, uhh 2, ugh 0, explain-command 16 from 2015) plus
  shell.how 271 stars, and parsing man pages well is a hard accuracy problem (BSD vs GNU pages). Same "crowded with
  tiny repos" shape as Round 1. Runner-up idea.
- **LaTeX error explainer, metadata scrubber for files**: GitHub search found 0 clear neighbours for the first and only
  an old Tor `MAT` (131 stars) for the second, but I found no proof of demand (no HN/SO numbers gathered), so I did not pick them. Not rejected on merit, just unproven.
- From Round 1 (not re-measured): bank-statement PDF to CSV, Hinglish to Devanagari, ATS resume checker, WhatsApp chat analyzer, Taiwan address romanizer.

## Lessons from Round 1 applied

1. Demand measured in views/points/stars, not anecdotes. 2. Broad audience (anyone who uses git).
3. Neighbours' weaknesses read from their own issues and push dates. 4. README opens with a real rendered output.
5. Every claim in the README is backed by a test that creates a real repository.

## Measured noise on real repositories (21 Dec 2026)

gitsos was run read-only on 182 git repositories on the author's Mac: 0 `STUCK`, 1 `CAREFUL`, 62 `TIP`.
Median 0.45 s per repository, slowest 2.4 s. The single `CAREFUL` was a real unreferenced commit
(its branch had been deleted, probably after a squash-merge), which is the known false-alarm class.
Before the "same parent / same subject" filter was added, amended commits were reported as lost; the
test `test_amend_is_not_reported_as_lost` now covers that.

On 24 Dec 2026, 60 fresh clones (`--depth 30`) of popular GitHub projects gave no finding at all; median 0.5 s, slowest 2.3 s on
a busy 4-core Linux machine. In a full clone of git/git (83,000 commits) a normal run takes 0.4 s. `--deep` runs `git fsck`:
about 40 s there.
