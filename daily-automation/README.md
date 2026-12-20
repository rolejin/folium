# daily-automation

Config-driven daily housekeeping. Edit `config.json`, then:

    python autowork.py            # dry run (default, changes nothing)
    python autowork.py --apply    # do it

Tasks: `organize` (sort by file type), `cleanup` (move old files to trash, never delete),
`backup` (dated zip, keep N), `daily_note` (create today's note). Reports go to `reports_dir`.

Schedule daily: `python autowork.py --print-cron 09:05` prints a ready-made crontab line; paste it into `crontab -e`.
Add a new task type by writing a function and registering it in `TASKS`.
