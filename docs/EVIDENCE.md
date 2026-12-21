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
| Bhupesh-V/ugit | 1,510 | Bash+fzf menu: undo the *last git command* (20+ commands) | picks from your command history, does not look at the repo state; no help in a conflict, a detached HEAD or a diverged branch; last push Apr 2025 |
| mapmeld/gitjk | 821 | "Undo what you just did" (Node) | last push Jul 2020; open issues: gives wrong advice for `git checkout <paths>`, breaks with aliases |
| SethRobertson/GitFixUm | 237 | Long document on fixing mistakes | document, not a tool |
| whatthefoo/ohshitgit | 146 | CLI menu of the ohshitgit recipes (Node) | last push Sep 2018; static menu, user must self-diagnose |
| dinakars777/git-time-machine | 75 | TUI to browse reflog | Rust TUI, shows history, does not diagnose |
| CedricPoint/git-undo, y7823366-oss/git-finds | 0 | brand new (Oct, Dec 2026) | tiny |
| ksylor/ohshitgit | 1,566 | the website | web page, not a tool |

Search queries tried: `git undo`, `git recover`, `git oops`, `git rescue`, `git mistakes`, `reflog`
(name + description). No tool found that *reads the repository's current state* (mid-rebase, detached HEAD, diverged,
orphaned commits in the reflog, stale lock file...) and says in plain words what happened and what to type.
That is the gap. Star ceiling of the neighbours: about 1.5 k (ugit, ohshitgit).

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
