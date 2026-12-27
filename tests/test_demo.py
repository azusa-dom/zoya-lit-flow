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
            "total_zotero_items": 11, "bib_total": 6, "bib_in_root": 4, "bib_missing_from_zotero": 2,
            "pdf_root_missing_from_zotero": 1, "preprint_upgrades": 1, "inbox_total": 5,
            "inbox_clean_dups": 1, "inbox_protected": 3, "inbox_to_move": 1, "missing_pdfs": 3,
        }
        self.assertEqual({k: self.data["summary"][k] for k in expected}, expected)

    def test_only_the_harmless_duplicate_is_trashed(self):
        actions = self.data["actions"]
        self.assertEqual([x["key"] for x in actions["clean_inbox_duplicates"]], ["SURVEY02"])
        reasons = {x["key"]: x["reason"] for x in self.data["inbox_protected"]}
        self.assertEqual(reasons, {
            "NOTED001": "有笔记", "HASPDF01": "保留的那份没有 PDF", "SAMENAME": "标题相同，第一作者不同",
        })

    def test_chinese_title_without_doi_is_found(self):
        missing = {x["bib_key"] for x in self.data["actions"]["file_after_import"]}
        self.assertEqual(missing, {"fern2024", "grove2025"})
        self.assertFalse(flow.distinctive(flow.norm_title("研究综述")))

    def test_pdf_paths_are_absolute(self):
        paths = [x["pdf_path"] for x in self.data["actions"]["file_after_import"] if "pdf_path" in x]
        self.assertEqual(len(paths), 1)
        self.assertTrue(Path(paths[0]).is_absolute())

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
        self.assertEqual([k for k, x in after.items() if x["deleted"]], ["SURVEY02"])
        self.assertEqual(after["NODOI001"]["DOI"], "10.5555/demo.2019.005")
        self.assertEqual(after["TRIAGE01"]["collections"], [3])
        self.assertIn(4, after["JOURNAL1"]["collections"])
        self.assertIn("superseded_preprint", after["PREPRINT"]["tags"])
        self.assertEqual(after["IMPORTED"]["collections"], [4])
        self.assertTrue(after["IMPORTED"]["pdfs"][0]["path"].endswith("fern2024_constructed_pipeline.pdf"))

        # Even if the list is wrong, the updater re-checks notes and PDFs before trashing
        forced = flow.generate_zotero_js({"clean_inbox_duplicates": [
            {"key": "NOTED001", "kept_key": "SURVEY01", "kept_col": ""},
            {"key": "HASPDF01", "kept_key": "NOPDF001", "kept_col": ""},
        ]})
        bad = self.demo / "forced.js"
        bad.write_text(forced, encoding="utf-8")
        out = run(bad, "apply")
        self.assertEqual(out["result"]["summary"]["skippedProtected"], 2)
        self.assertFalse(any(x["deleted"] for x in out["items"].values()))


if __name__ == "__main__":
    unittest.main()
