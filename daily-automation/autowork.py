#!/usr/bin/env python3
"""Daily work automation runner (stdlib only).

Usage:
  python autowork.py                 # dry run: shows what would happen
  python autowork.py --apply         # actually do it
  python autowork.py --config my.json --apply
  python autowork.py --undo ~/autowork-reports/<stamp>.moves.json   # restore moved files

Safety: nothing is ever deleted; "cleanup" moves files into a trash folder.
Every run writes a markdown report to the reports directory.
"""
import argparse, datetime as dt, hashlib, json, shutil, subprocess, sys, time, zipfile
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


MOVES = []  # (src, dest) of every real move this run; written out so a run can be undone


def move(src: Path, dest: Path, apply: bool, log):
    dest = unique(dest)
    log.append(f"- {'moved' if apply else 'would move'}: `{src}` -> `{dest}`")
    if apply:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        MOVES.append((str(src), str(dest)))


def undo(manifest: Path):
    """Reverse a previous run's moves (newest first). Never overwrites anything."""
    for src, dest in reversed(json.loads(manifest.read_text(encoding="utf-8"))):
        s, d = Path(src), Path(dest)
        if not d.exists():
            print(f"skip (gone): {d}"); continue
        back = unique(s)
        back.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(d), str(back)); print(f"restored: {back}")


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
    """Create today's daily note; carry over unchecked `- [ ]` items from the latest earlier note."""
    folder = expand(cfg["folder"])
    today = dt.date.today().isoformat()
    path = folder / f"{today}.md"
    if path.exists():
        log.append(f"- exists: `{path}`"); return
    body = cfg.get("template", "# {date}\n\n## Top 3\n- \n\n## Notes\n\n## Done\n").format(date=today)
    earlier = sorted(f for f in folder.glob("????-??-??.md") if f.stem < today) if folder.is_dir() else []
    if earlier:
        todo = [l for l in earlier[-1].read_text(encoding="utf-8").splitlines() if l.startswith("- [ ]")]
        if todo:
            body += f"\n## Carried over from {earlier[-1].stem}\n" + "\n".join(todo) + "\n"
            log.append(f"- carried over {len(todo)} unchecked item(s) from `{earlier[-1].name}`")
    log.append(f"- {'created' if apply else 'would create'} `{path}`")
    if apply:
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


def _sha(f: Path):
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def task_dedupe(cfg, apply, log):
    """Find byte-identical files. Report only, unless action=trash (then extras are moved, oldest kept)."""
    folder = expand(cfg["folder"])
    if not folder.is_dir():
        log.append(f"- skipped: `{folder}` does not exist"); return
    by_size = {}
    for f in folder.rglob("*"):
        if f.is_file() and not f.name.startswith(".") and f.stat().st_size > 0:
            by_size.setdefault(f.stat().st_size, []).append(f)
    found = 0
    for group in by_size.values():
        if len(group) < 2:
            continue
        by_hash = {}
        for f in group:
            by_hash.setdefault(_sha(f), []).append(f)
        for dupes in by_hash.values():
            if len(dupes) < 2:
                continue
            dupes.sort(key=lambda f: (f.stat().st_mtime, str(f)))
            found += len(dupes) - 1
            log.append(f"- duplicates of `{dupes[0]}`: " + ", ".join(f"`{d.name}`" for d in dupes[1:]))
            if cfg.get("action") == "trash":
                for d in dupes[1:]:
                    move(d, expand(cfg["trash"]) / dt.date.today().isoformat() / d.name, apply, log)
    if not found:
        log.append("- no duplicates")


def task_large_files(cfg, apply, log):
    """Report the biggest files in a folder tree (never touches them)."""
    folder, mb = expand(cfg["folder"]), cfg.get("min_mb", 100)
    if not folder.is_dir():
        log.append(f"- skipped: `{folder}` does not exist"); return
    big = sorted(((f.stat().st_size, f) for f in folder.rglob("*") if f.is_file()), reverse=True)
    big = [(sz, f) for sz, f in big if sz >= mb * 1048576][: cfg.get("top", 20)]
    log.extend(f"- {sz / 1048576:,.0f} MB `{f}`" for sz, f in big)
    if not big:
        log.append(f"- nothing over {mb} MB")


def task_git_status(cfg, apply, log):
    """List repos under a folder that have uncommitted changes or unpushed commits."""
    root = expand(cfg["folder"])
    if not root.is_dir():
        log.append(f"- skipped: `{root}` does not exist"); return
    def git(repo, *a):
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=60)
    dirty = 0
    for repo in sorted(p for p in root.iterdir() if (p / ".git").exists()):
        changed = [l for l in git(repo, "status", "--porcelain").stdout.splitlines() if l.strip()]
        ahead = git(repo, "rev-list", "--count", "@{u}..HEAD")
        n_ahead = int(ahead.stdout.strip() or 0) if ahead.returncode == 0 else 0
        if changed or n_ahead:
            dirty += 1
            log.append(f"- `{repo.name}`: {len(changed)} uncommitted, {n_ahead} unpushed")
    if not dirty:
        log.append("- all repos clean and pushed")


TASKS = {"organize": task_organize, "cleanup": task_cleanup, "backup": task_backup,
         "daily_note": task_notes, "dedupe": task_dedupe, "large_files": task_large_files,
         "git_status": task_git_status}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.json")))
    ap.add_argument("--apply", action="store_true", help="really perform actions")
    ap.add_argument("--print-cron", metavar="HH:MM", help="print a crontab line that runs this daily, then exit")
    ap.add_argument("--print-schtasks", metavar="HH:MM", help="print a Windows Task Scheduler command that runs this daily, then exit")
    ap.add_argument("--undo", metavar="MANIFEST", help="restore files moved by an earlier run (a .moves.json file in reports_dir)")
    ap.add_argument("--only", metavar="NAME", help="run only the task with this name")
    a = ap.parse_args(argv)
    if a.undo:
        undo(Path(a.undo)); return 0
    if a.print_schtasks:
        h, m = a.print_schtasks.split(":")
        cmd = f'\\"{sys.executable}\\" \\"{Path(__file__).resolve()}\\" --config \\"{Path(a.config).resolve()}\\" --apply'
        print(f'schtasks /Create /F /SC DAILY /ST {int(h):02d}:{int(m):02d} /TN "autowork" /TR "{cmd}"')
        return 0
    if a.print_cron:
        h, m = a.print_cron.split(":")
        print(f"{int(m)} {int(h)} * * * {sys.executable} {Path(__file__).resolve()} --config {Path(a.config).resolve()} --apply")
        return 0
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    MOVES.clear()
    lines = [f"# Run {dt.datetime.now():%Y-%m-%d %H:%M} ({'APPLY' if a.apply else 'DRY RUN'})"]
    failed = 0
    for t in cfg["tasks"]:
        if not t.get("enabled", True) or (a.only and t["name"] != a.only):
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
        stamp = f"{dt.datetime.now():%Y-%m-%d_%H%M}"
        (rep / f"{stamp}.md").write_text(text, encoding="utf-8")
        if MOVES:
            (rep / f"{stamp}.moves.json").write_text(json.dumps(MOVES, ensure_ascii=False), encoding="utf-8")
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
