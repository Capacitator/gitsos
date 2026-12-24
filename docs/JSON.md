# JSON output

Run `python -m gitsos PATH --json` to get repository state and findings as JSON.
The command can exit with status `1` and still produce valid JSON when a finding
reports that Git is stuck.

## Schema version 1

| Field | Value |
| --- | --- |
| `schema_version` | Integer `1`. Check this field before interpreting the rest of the output. |
| `folder` | Absolute path of the folder gitsos looked at. Run the commands there: they do not include a `cd`. |
| `branch` | Current branch name, or `null` on a detached HEAD. |
| `head` | Current commit ID, or `null` if there is no commit yet. |
| `upstream` | Upstream branch name, or `null` if unavailable. |
| `operation` | In-progress Git operation name, or `null`. |
| `status` | Object with `staged`, `modified`, `untracked`, and `conflicted` arrays of path strings, relative to the folder gitsos was run in (same as in the commands). |
| `findings` | Array of finding objects, which can be empty. |

Each finding has an `id` (identifier), `severity` (`stuck`, `careful`, or `tip`),
`title` (short summary), `why` (explanation), and `options` (array of suggested actions).
Each option has a `key` (identifier), `label` (short description), `risk` (`safe`,
`rewrites history`, or `can lose uncommitted work`), and `steps` (ordered array).
Each step has a `cmd` (command string, or `null` for a manual step) and a `note`
(explanatory string, possibly empty).
