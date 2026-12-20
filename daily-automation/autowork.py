#!/usr/bin/env python3
"""Daily work automation runner (stdlib only).

Usage:
  python autowork.py                 # dry run: shows what would happen
  python autowork.py --apply         # actually do it
  python autowork.py --config my.json --apply

Safety: nothing is ever deleted; "cleanup" moves files into a trash folder.
Every run writes a markdown report to the reports directory.
"""
import argparse, datetime as dt, json, shutil, sys, time, zipfile
from pathlib import Path

DEFAULT_CATEGORIES = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".heic"],
    "Documents": [".pdf", ".doc", ".docx", ".txt", ".md", ".ppt", ".pptx", ".rtf"],
    "Spreadsheets": [".xls", ".xlsx", ".csv", ".tsv"],
    "Archives": [".zip", ".tar", ".gz", ".7z", ".rar"],
    "Installers": [".exe", ".msi", ".dmg", ".pkg", ".deb"],
    "Media": [".mp3", ".mp4", ".mov", ".wav", ".mkv"],
    "Code": [".py", ".js", ".json", ".html", ".css", ".ipynb"],
}


def expand(p):
    return Path(str(p)).expanduser()


def unique(dest: Path) -> Path:
    if not dest.exists():
        return dest
    i = 1
    while True:
        cand = dest.with_name(f"{dest.stem}_{i}{dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


def move(src: Path, dest: Path, apply: bool, log):
    dest = unique(dest)
    log.append(f"- {'moved' if apply else 'would move'}: `{src}` -> `{dest}`")
    if apply:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))


def task_organize(cfg, apply, log):
    """Sort loose files in a folder into category subfolders by extension."""
    folder = expand(cfg["folder"])
    cats = cfg.get("categories", DEFAULT_CATEGORIES)
    if not folder.is_dir():
        log.append(f"- skipped: `{folder}` does not exist"); return
    for f in sorted(folder.iterdir()):
        if not f.is_file() or f.name.startswith("."):
            continue
        for cat, exts in cats.items():
            if f.suffix.lower() in exts:
                move(f, folder / cat / f.name, apply, log); break


def task_cleanup(cfg, apply, log):
    """Move files older than N days into a trash folder (never deletes)."""
    folder, trash = expand(cfg["folder"]), expand(cfg["trash"])
    cutoff = time.time() - cfg.get("older_than_days", 30) * 86400
    if not folder.is_dir():
        log.append(f"- skipped: `{folder}` does not exist"); return
    for f in sorted(folder.iterdir()):
        if f.is_file() and not f.name.startswith(".") and f.stat().st_mtime < cutoff:
            move(f, trash / dt.date.today().isoformat() / f.name, apply, log)


def task_backup(cfg, apply, log):
    """Zip a folder into the backup directory, keeping the newest N archives."""
    src, out = expand(cfg["folder"]), expand(cfg["dest"])
    keep = cfg.get("keep", 7)
    if not src.is_dir():
        log.append(f"- skipped: `{src}` does not exist"); return
    name = out / f"{src.name}-{dt.date.today().isoformat()}.zip"
    log.append(f"- {'created' if apply else 'would create'} backup `{name}`")
    if not apply:
        return
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED) as z:
        for f in src.rglob("*"):
            if f.is_file():
                z.write(f, f.relative_to(src.parent))
    old = sorted(out.glob(f"{src.name}-*.zip"))[:-keep]
    for o in old:
        move(o, out / "_old" / o.name, True, log)


def task_notes(cfg, apply, log):
    """Create today's daily note from a template if it does not exist."""
    folder = expand(cfg["folder"])
    path = folder / f"{dt.date.today().isoformat()}.md"
    if path.exists():
        log.append(f"- exists: `{path}`"); return
    body = cfg.get("template", "# {date}\n\n## Top 3\n- \n\n## Notes\n\n## Done\n").format(
        date=dt.date.today().isoformat())
    log.append(f"- {'created' if apply else 'would create'} `{path}`")
    if apply:
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


TASKS = {"organize": task_organize, "cleanup": task_cleanup,
         "backup": task_backup, "daily_note": task_notes}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.json")))
    ap.add_argument("--apply", action="store_true", help="really perform actions")
    ap.add_argument("--print-cron", metavar="HH:MM", help="print a crontab line that runs this daily, then exit")
    a = ap.parse_args(argv)
    if a.print_cron:
        h, m = a.print_cron.split(":")
        print(f"{int(m)} {int(h)} * * * {sys.executable} {Path(__file__).resolve()} --config {Path(a.config).resolve()} --apply")
        return 0
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    lines = [f"# Run {dt.datetime.now():%Y-%m-%d %H:%M} ({'APPLY' if a.apply else 'DRY RUN'})"]
    failed = 0
    for t in cfg["tasks"]:
        if not t.get("enabled", True):
            continue
        lines.append(f"\n## {t['name']} ({t['type']})")
        try:
            TASKS[t["type"]](t, a.apply, lines)
        except Exception as e:  # one failing task must not stop the others
            failed += 1
            lines.append(f"- ERROR: {e!r}")
    rep = expand(cfg.get("reports_dir", "~/autowork-reports"))
    text = "\n".join(lines) + "\n"
    if a.apply:
        rep.mkdir(parents=True, exist_ok=True)
        (rep / f"{dt.datetime.now():%Y-%m-%d_%H%M}.md").write_text(text, encoding="utf-8")
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
