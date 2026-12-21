# Contributing

Small, boring, well-tested changes are the best kind. If you have ever been stuck in git, you already
know something gitsos does not: **the most useful contribution is a new situation**.

## Setup

```bash
git clone https://github.com/Capacitator/gitsos && cd gitsos
python3 -m unittest discover -s tests -v   # Python 3.9+, git 2.23+, no other dependencies
python3 -m gitsos --sandbox list           # the broken repositories you can try it on
```

## Adding a situation (detector)

1. Add a builder to `gitsos/sandbox.py` that creates a real repository in that state (copy a small one such
   as `lock_file`) and add it to `SCENARIOS` and `DESCRIPTIONS`.
2. Add a function to `gitsos/detect.py` that returns `Finding`s and call it from `diagnose()`.
   A finding has plain-English `why`, and one or more `Option`s. Each option has `Step`s: a command the user
   can paste, or a manual step (`cmd=None`). Label every option `SAFE`, `HISTORY` or `LOSES`.
3. Write three tests:
   - `tests/test_scenarios.py`: the sandbox is diagnosed as you described;
   - `tests/test_fixes.py`: `run_option()` runs the suggested commands **exactly as printed** and plain git
     confirms the problem is gone and no work was lost;
   - a look-alike healthy repository that stays quiet. A detector without this test will not be merged.
4. Document it in `docs/WHAT-IT-CHECKS.md`.

## Rules of the project

- **Read-only.** gitsos may only run the git commands listed in `READ_ONLY_COMMANDS` (`gitsos/git.py`). Suggesting a
  command is fine, running one is not.
- **Standard library only.** No dependencies, no network, no telemetry.
- **Never suggest `git push --force`** without a loud warning, and prefer `--force-with-lease`.
- **False alarms are bugs.** `STUCK` means git is blocked. `CAREFUL` means work could be lost. Everything else is a `TIP`.
  Before a PR, run gitsos on a few of your own repositories and say what it printed.
- Wording is for students and tired people at 2 a.m.: short sentences, no jargon without a gloss.
