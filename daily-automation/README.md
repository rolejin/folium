# daily-automation

Config-driven daily housekeeping, standard library only (Python 3.8+). Edit `config.json`, then:

    python autowork.py            # dry run (default, changes nothing)
    python autowork.py --apply    # do it
    python autowork.py --only "Daily note" --apply

Safety: nothing is ever deleted. Cleanup/dedupe move files to a trash folder, and every `--apply`
run that moved files writes `<stamp>.moves.json` next to its report, so you can reverse it:

    python autowork.py --undo ~/autowork-reports/<stamp>.moves.json

## Tasks
| type | what it does |
|---|---|
| `organize` | sort loose files in a folder into Images/Documents/... by extension |
| `cleanup` | move files older than N days to a dated trash folder |
| `backup` | dated zip of a folder, keep the newest N (older ones go to `_old`) |
| `daily_note` | create today's note, carrying over unchecked `- [ ]` items from the last note |
| `dedupe` | find identical files; report only (add `"action": "trash", "trash": "..."` to move extras) |
| `large_files` | report files over `min_mb` |
| `git_status` | list repos in a folder with uncommitted or unpushed work |

Disable a task with `"enabled": false`. Every run writes a markdown report to `reports_dir`.

## Run it every day
Windows (Task Scheduler): run `python autowork.py --print-schtasks 09:05` and paste the printed line into a terminal.
macOS/Linux: `python autowork.py --print-cron 09:05` prints a line for `crontab -e`.

Recommended first week: run the dry run, read the output, then schedule it with `--apply`.
Add a new task type by writing a function `(cfg, apply, log)` and registering it in `TASKS`.
