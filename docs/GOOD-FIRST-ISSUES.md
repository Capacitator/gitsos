# Good first issues (drafts, to be pasted as GitHub issues)

Suggested labels: `good first issue`, `detector`, `docs`, `help wanted`.
Every detector issue needs: a sandbox scenario, a "diagnosed" test, a "fix works as printed" test, and a quiet look-alike.

## 1. Squash-merged branches are reported as lost commits
**Labels:** help wanted, detector
After `gh pr merge --squash --delete-branch`, the old branch tip is unreachable but its *content* is in `main`.
Compare `git patch-id`/`git cherry` against upstream, or check whether the diff of the tip is contained in recent history,
and hide those. Needs a sandbox scenario `squash-merged`.

## 2. `git stash pop` that conflicted
**Labels:** good first issue, detector
After a conflicting `stash pop` the stash is kept and files are conflicted, but no merge is "in progress".
Detect conflicted files with no operation and explain `git restore`/`git checkout --theirs`, `git add`, `git stash drop`.

## 3. Committed a secret or a huge file by mistake (not pushed)
**Labels:** detector
Detect files over a size limit or named like `.env`/`id_rsa` in unpushed commits and explain
`git reset --soft HEAD~N` + `.gitignore`, and when to rotate the secret (always, if pushed).

## 4. Push rejected "non-fast-forward" after `commit --amend` or rebase
**Labels:** detector
Recognise "my branch was rewritten after pushing" (same patch, new sha, upstream not an ancestor) and suggest
`--force-with-lease` instead of the diverged message, with a warning.

## 5. Submodules and worktrees
**Labels:** help wanted
Run gitsos inside a submodule and inside a `git worktree`; fix what breaks (`gitdir` paths, `display_path`), add a sandbox scenario for each.

## 6. `--json` schema docs and a stable `schema_version`
**Labels:** good first issue, docs
Document the fields in `docs/JSON.md`, add `"schema_version": 1`, and a test that locks the keys.

## 7. Translate the README: Hindi, Traditional Chinese, Spanish, Portuguese
**Labels:** good first issue, docs
Put it in `docs/README.<lang>.md`, keep code blocks in English. Translating the *output* strings is a separate, bigger issue (needs an i18n layer).

## 8. Shell integration: show a hint in the prompt when something is STUCK
**Labels:** help wanted
`gitsos --prompt` prints one short word (`rebase`, `merge`, ...) or nothing, fast (<30 ms), for use in PS1 and starship.

## 9. Windows support check
**Labels:** good first issue
Run the test suite on `windows-latest` in CI; fix path quoting in `detect.q()` (it uses POSIX `shlex.quote`) and show PowerShell-safe commands.

## 10. Real-world false-alarm report
**Labels:** help wanted
Run `gitsos` on 5 of your own repositories and open an issue for each `CAREFUL` finding that was not a real problem.
This is the best way to improve it. Please paste the output with private names removed.
