import json, os, tempfile, time, unittest, zipfile
from pathlib import Path
import autowork


def run(tmp, tasks, apply=True):
    cfg = Path(tmp) / "c.json"
    cfg.write_text(json.dumps({"reports_dir": str(Path(tmp) / "rep"), "tasks": tasks}))
    return autowork.main(["--config", str(cfg)] + (["--apply"] if apply else []))


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(); self.t = Path(self.d.name)
    def tearDown(self):
        self.d.cleanup()

    def test_dry_run_changes_nothing(self):
        (self.t / "a.png").touch()
        run(self.t, [{"name": "o", "type": "organize", "folder": str(self.t)}], apply=False)
        self.assertTrue((self.t / "a.png").exists())
        self.assertFalse((self.t / "rep").exists())

    def test_organize_and_no_overwrite(self):
        (self.t / "a.png").write_text("new"); (self.t / "Images").mkdir()
        (self.t / "Images" / "a.png").write_text("old")
        run(self.t, [{"name": "o", "type": "organize", "folder": str(self.t)}])
        self.assertEqual((self.t / "Images" / "a.png").read_text(), "old")
        self.assertEqual((self.t / "Images" / "a_1.png").read_text(), "new")

    def test_cleanup_moves_only_old_files(self):
        old, new = self.t / "dl" / "old.txt", self.t / "dl" / "new.txt"
        old.parent.mkdir(); old.touch(); new.touch()
        past = time.time() - 60 * 86400; os.utime(old, (past, past))
        run(self.t, [{"name": "c", "type": "cleanup", "folder": str(self.t / "dl"),
                      "trash": str(self.t / "trash"), "older_than_days": 30}])
        self.assertFalse(old.exists()); self.assertTrue(new.exists())
        self.assertEqual(len(list((self.t / "trash").rglob("old.txt"))), 1)

    def test_backup_and_rotation(self):
        (self.t / "docs").mkdir(); (self.t / "docs" / "x.txt").write_text("hi")
        bk = self.t / "bk"; bk.mkdir()
        for i in range(9):
            (bk / f"docs-2020-01-0{i+1}.zip").touch()
        run(self.t, [{"name": "b", "type": "backup", "folder": str(self.t / "docs"),
                      "dest": str(bk), "keep": 7}])
        self.assertEqual(len(list(bk.glob("docs-*.zip"))), 7)
        z = next(bk.glob(f"docs-{__import__('datetime').date.today()}.zip"))
        self.assertIn("docs/x.txt", zipfile.ZipFile(z).namelist())

    def test_failing_task_does_not_stop_others(self):
        rc = run(self.t, [{"name": "bad", "type": "backup", "folder": 123},
                          {"name": "n", "type": "daily_note", "folder": str(self.t / "n")}])
        self.assertEqual(rc, 1); self.assertEqual(len(list((self.t / "n").glob("*.md"))), 1)

    def test_undo_restores_moved_files(self):
        (self.t / "a.png").write_text("x")
        run(self.t, [{"name": "o", "type": "organize", "folder": str(self.t)}])
        self.assertFalse((self.t / "a.png").exists())
        autowork.main(["--undo", str(next((self.t / "rep").glob("*.moves.json")))])
        self.assertEqual((self.t / "a.png").read_text(), "x")

    def test_daily_note_carries_over_unchecked(self):
        n = self.t / "n"; n.mkdir()
        (n / "2020-01-01.md").write_text("- [x] done\n- [ ] still open\n")
        run(self.t, [{"name": "n", "type": "daily_note", "folder": str(n)}])
        today = next(f for f in n.glob("*.md") if f.stem != "2020-01-01")
        self.assertIn("- [ ] still open", today.read_text())
        self.assertNotIn("done", today.read_text())

    def test_dedupe_reports_by_default_and_trashes_on_request(self):
        d = self.t / "d"; d.mkdir()
        (d / "a.txt").write_text("same"); (d / "b.txt").write_text("same"); (d / "c.txt").write_text("diff")
        os.utime(d / "a.txt", (1, 1))
        run(self.t, [{"name": "x", "type": "dedupe", "folder": str(d)}])
        self.assertEqual(len(list(d.glob("*.txt"))), 3)
        run(self.t, [{"name": "x", "type": "dedupe", "folder": str(d), "action": "trash",
                      "trash": str(self.t / "tr")}])
        self.assertTrue((d / "a.txt").exists()); self.assertFalse((d / "b.txt").exists())
        self.assertTrue((d / "c.txt").exists())

    def test_large_files_reports_without_moving(self):
        (self.t / "big.bin").write_bytes(b"0" * 2_097_152)
        rc = run(self.t, [{"name": "l", "type": "large_files", "folder": str(self.t), "min_mb": 1}])
        self.assertEqual(rc, 0); self.assertTrue((self.t / "big.bin").exists())


if __name__ == "__main__":
    unittest.main()
