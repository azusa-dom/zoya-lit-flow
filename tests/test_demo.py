"""Audit the made-up demo library, then run the generated updater against a mock Zotero."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "scripts")]
import make_demo  # noqa: E402
import zotero_audit_and_sync as flow  # noqa: E402

SCRIPT = ROOT / "scripts/zotero_audit_and_sync.py"


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.demo = Path(cls.temp.name) / "demo"
        make_demo.build(cls.demo)
        cls.database = (cls.demo / "zotero/zotero.sqlite").read_bytes()
        done = cls.audit(
            "--bib", "references.bib", "--pdf-root", "pdfs", "--rules", "rules.json",
            "--inbox-collection", make_demo.INBOX, "--out-dir", "out",
        )
        assert done.returncode == 0, done.stderr
        cls.data = json.loads((cls.demo / "out/audit_data.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @classmethod
    def audit(cls, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--zotero-dir", "zotero", *args],
            cwd=cls.demo, capture_output=True, text=True, encoding="utf-8",
        )

    def test_counts_shown_in_the_readme(self):
        expected = {
            "total_zotero_items": 11, "bib_total": 6, "bib_missing_from_zotero": 2, "bib_only_outside_root": 1,
            "bib_manual_review": 3, "pdf_manual_review": 1, "preprint_upgrades": 1, "inbox_total": 5,
            "inbox_duplicate_candidates": 4, "inbox_to_move": 1, "missing_pdfs": 3,
        }
        self.assertEqual({k: self.data["summary"][k] for k in expected}, expected)

    def test_duplicates_say_which_copy_has_the_note_or_pdf(self):
        rows = {
            x["key"]: (x["kept_key"], x["note_count"], x["has_pdf"], x["kept_ann_count"], x["kept_has_pdf"])
            for x in self.data["manual_review"]["inbox_candidates"]
        }
        self.assertEqual(rows, {
            "SURVEY02": ("SURVEY01", 0, False, 2, True), "NOTED001": ("SURVEY01", 1, False, 2, True),
            "HASPDF01": ("NOPDF001", 0, True, 0, False), "SAMENAME": ("CHINESE1", 0, True, 0, True),
        })

    def test_chinese_title_without_doi_is_not_reported_missing(self):
        missing = {x["bib_key"] for x in self.data["actions"]["file_after_import"]}
        self.assertEqual(missing, {"fern2024", "grove2025"})
        self.assertIn("shili2020", self.data["manual_review"]["bib_keys"])
        self.assertFalse(flow.distinctive(flow.norm_title("研究综述")))

    def test_trailing_punctuation_does_not_hide_a_doi(self):
        self.assertEqual(flow.norm_doi("https://doi.org/10.5555/Demo.1. "), "10.5555/demo.1")

    def test_report_says_why_an_entry_needs_checking(self):
        report = (self.demo / "out/00_zotero_audit_report.md").read_text(encoding="utf-8")
        self.assertIn("- 书目 `amber2021`：3 条记录共用这个 DOI", report)
        self.assertIn("- 书目 `shili2020`：只有题名对得上", report)

    def test_zotero_database_is_untouched(self):
        self.assertEqual((self.demo / "zotero/zotero.sqlite").read_bytes(), self.database)

    def test_mistyped_paths_stop_the_run(self):
        for flag in ("--bib", "--rules", "--pdf-root", "--zotero-dir"):
            done = self.audit(flag, "typo", "--out-dir", "unused")
            self.assertEqual(done.returncode, 2, flag)
            self.assertIn("not found", done.stderr)
        self.assertFalse((self.demo / "unused").exists())

    def test_unknown_root_collection_lists_the_real_ones(self):
        done = self.audit("--root-collection", "Thesis", "--out-dir", "other")
        self.assertIn("随手存", done.stderr)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_updater_against_a_mock_zotero(self):
        items, _ = flow.read_zotero_snapshot(str(self.demo / "zotero"))
        paths = ["文献", make_demo.INBOX, make_demo.SURVEYS, make_demo.METHODS, make_demo.LOOSE]
        library = self.demo / "library.json"
        entries = [
            {
                "id": i, "key": v["key"], "title": v["fields"]["title"], "DOI": v["fields"].get("DOI", ""),
                "collections": [paths.index(c) + 1 for c in v["cols"]], "notes": v["note_count"],
                "pdfs": [{"path": p["path"], "annotations": v["ann_count"]} for p in v["pdfs"]],
            }
            for i, v in items.items()
        ]
        # fern2024 as it looks after importing 01_missing_from_zotero.bib
        entries.append({
            "id": 999, "key": "IMPORTED", "title": "A constructed pipeline whose PDF is on disk but not in Zotero",
            "DOI": "10.5555/demo.2024.006", "collections": [], "notes": 0, "pdfs": [],
        })
        library.write_text(json.dumps({
            "items": entries,
            "collections": [
                {"id": n, "name": p.split("/")[-1], "parentID": 1 if "/" in p else None}
                for n, p in enumerate(paths, 1)
            ],
        }), encoding="utf-8")

        def run(updater, *mode):
            done = subprocess.run(
                ["node", str(ROOT / "tests/zotero_mock.js"), str(updater), str(library), *mode],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            return json.loads(done.stdout)

        updater = self.demo / "out/02_zotero_update.js"
        preview = run(updater)
        self.assertFalse(any(x.get("saved") or x["deleted"] for x in preview["items"].values()))

        after = run(updater, "apply")["items"]
        self.assertFalse(any(x["deleted"] for x in after.values()))
        self.assertEqual(after["NODOI001"].get("DOI"), "")
        self.assertEqual(after["TRIAGE01"]["collections"], [2, 3])  # added to 01_综述, still in the inbox
        self.assertEqual(after["JOURNAL1"]["collections"], [5, 2])
        self.assertEqual(after["IMPORTED"]["collections"], [2])


if __name__ == "__main__":
    unittest.main()
