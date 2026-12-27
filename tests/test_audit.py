"""Synthetic Zotero-subset fixture, never a user's profile."""
import csv
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import zotero_audit_and_sync as audit


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE libraries(libraryID, type);
CREATE TABLE collections(collectionID, collectionName, parentCollectionID, key, libraryID);
CREATE TABLE deletedCollections(collectionID);
CREATE TABLE itemTypes(itemTypeID, typeName);
CREATE TABLE items(itemID, key, itemTypeID, dateAdded, dateModified, libraryID);
CREATE TABLE deletedItems(itemID);
CREATE TABLE itemData(itemID, fieldID, valueID);
CREATE TABLE itemDataValues(valueID, value);
CREATE TABLE fields(fieldID, fieldName);
CREATE TABLE collectionItems(itemID, collectionID);
CREATE TABLE itemAttachments(itemID, parentItemID, contentType, path);
CREATE TABLE itemAnnotations(itemID,parentItemID);
CREATE TABLE itemNotes(itemID,parentItemID);
INSERT INTO libraries VALUES (1,'user'), (3,'group');
INSERT INTO collections VALUES (1,'Library',NULL,'ROOT',1),
 (2,'Inbox',1,'INBOX',1), (3,'Filed',1,'FILED',1), (4,'Library',NULL,'ROOT',3);
INSERT INTO itemTypes VALUES (1,'journalArticle'),(2,'attachment'),(3,'note'),(4,'annotation');
INSERT INTO items VALUES
 (1,'PAPER001',1,'1','2',1), (2,'PAPER002',1,'2','3',1),
 (3,'PAPER003',1,'3','4',1), (4,'PAPER001',1,'4','5',3),
 (5,'ATTACH01',2,'5','5',1), (6,'NOTE0001',3,'6','6',1),
 (7,'ANNOT001',4,'7','7',1), (8,'PAPER008',1,'8','8',1);
INSERT INTO fields VALUES (1,'title'),(2,'DOI');
INSERT INTO itemData VALUES (1,1,1),(2,1,1),(3,1,1),(4,1,2),
 (1,2,3),(2,2,3),(3,2,4),(8,1,5);
INSERT INTO itemDataValues VALUES (1,'A long shared title for testing'), (2,'GROUP-PRIVATE-TITLE'),
 (3,'10.0000/a'),(4,'10.0000/b'),(5,'=Sample title');
INSERT INTO collectionItems VALUES (1,3),(2,2),(3,2),(4,4),(8,2);
INSERT INTO itemAttachments VALUES (5,2,'application/pdf','storage:shared.pdf');
INSERT INTO itemNotes VALUES (6,2);
INSERT INTO itemAnnotations VALUES (7,5);
"""


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.out = self.base / "bundle"
        self.db = sqlite3.connect(self.base / "zotero.sqlite")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.db.commit()
        self.snapshot = list(self.db.iterdump())
        self.command = [sys.executable, "-B", audit.__file__, "--zotero-dir", str(self.base),
                        "--root-collection", "Library", "--inbox-collection", "Library/Inbox",
                        "--out-dir", str(self.out)]

    def run_audit(self, *args):
        res = subprocess.run([*self.command, *args], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.snapshot, list(self.db.iterdump()))
        self.assertEqual(len(list(self.out.iterdir())), 5)
        for p in self.out.iterdir():
            self.assertNotIn("GROUP-PRIVATE-TITLE", p.read_text(encoding="utf-8"))
        return json.loads((self.out / "audit_data.json").read_text(encoding="utf-8"))

    def test_personal_library_and_wal(self):
        items, cols = audit.read_zotero_snapshot(self.base)
        self.assertEqual(len(items), 4)
        self.assertEqual(len(cols), 3)
        self.assertEqual(items[2]["ann_count"], 1)
        self.assertEqual(items[2]["note_count"], 1)
        self.assertNotIn(4, items)
        self.assertEqual(self.snapshot, list(self.db.iterdump()))

    def test_duplicates_do_not_generate_removal_or_doi_actions(self):
        report = self.run_audit()
        candidates = report["manual_review"]["inbox_candidates"]
        self.assertEqual([r["key"] for r in candidates], ["PAPER002"])
        self.assertEqual(candidates[0]["ann_count"], 1)
        js = (self.out / "02_zotero_update.js").read_text(encoding="utf-8")
        for forbidden in ["deleted = true", "removeFromCollection", "backfill_dois",
                          "clean_inbox_duplicates", "RecognizeDocument", "setField("]:
            self.assertNotIn(forbidden, js)
        self.assertIn("const DRY_RUN = true;", js)
        self.assertIn("const ALLOW_PDF_IMPORTS = false;", js)
        with (self.out / "missing_pdfs.csv").open(encoding="utf-8") as f:
            self.assertIn("'=Sample title", [r["title"] for r in csv.DictReader(f)])

    def test_conflicting_title_and_duplicate_doi_manual_only(self):
        bib = self.base / "input.bib"
        bib.write_text("@article{conflict,title={A long shared title for testing},doi={10.0000/z}}\n"
                       "@article{shared,title={Other},doi={10.0000/a}}\n"
                       "@article{new,title={Unique},doi={10.0000/f}}\n", encoding="utf-8")
        report = self.run_audit("--bib", bib)
        self.assertEqual(report["manual_review"]["bib_keys"], ["conflict", "shared"])
        self.assertEqual([e["bib_key"] for e in report["actions"]["file_after_import"]], ["new"])
        self.assertEqual(report["summary"]["bib_missing_from_zotero"], 1)

    def test_pdf_name_collision_does_not_create_a_link(self):
        root = self.base / "pdfs"
        target = root / "01_Other"
        target.mkdir(parents=True)
        att = self.base / "storage" / "ATTACH01"
        att.mkdir(parents=True)
        (att / "shared.pdf").write_bytes(b"one")
        (target / "shared.pdf").write_bytes(b"two")
        (target / "renamed.pdf").write_bytes(b"one")
        (target / "extra.pdf").write_bytes(b"three")
        rules = self.base / "rules.json"
        rules.write_text('{"by_pdf_filename":{"extra.pdf":{"attach_to_key":"PAPER003"}}}')
        report = self.run_audit("--pdf-root", root, "--rules", rules)
        self.assertEqual(report["manual_review"]["pdf_filenames"], ["shared.pdf"])
        self.assertEqual(len(report["actions"]["link_to_collection"]), 1)
        self.assertNotIn("remove_from_collection", report["actions"]["link_to_collection"][0])
        self.assertEqual(report["actions"]["attach_pdfs_to_existing"][0]["parent_key"], "PAPER003")

    def test_fail_closed_on_unsupported_schema(self):
        self.db.execute("DROP TABLE itemAnnotations")
        with self.assertRaises(sqlite3.OperationalError):
            audit.read_zotero_snapshot(self.base)

    def test_fail_closed_on_ambiguous_paths(self):
        self.db.execute("INSERT INTO collections VALUES (7,'Inbox',1,'OTHER',1)")
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            audit.read_zotero_snapshot(self.base)

    def test_missing_db_or_bib_creates_nothing(self):
        with self.assertRaises(FileNotFoundError):
            audit.read_zotero_snapshot(self.base / "not-a-db")
        res = subprocess.run([*self.command, "--bib", self.base / "no.bib"], capture_output=True)
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse(self.out.exists())

    def test_refuses_previous_output(self):
        self.run_audit()
        p = self.out / "audit_data.json"
        p.write_text("keep")
        res = subprocess.run(self.command, capture_output=True)
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(p.read_text(), "keep")

    @unittest.skipUnless(shutil.which("node"), "optional Node for Zotero JS mock")
    def test_generated_script_with_mock_objects(self):
        plan = {"link_to_collection": [{"key": "PAPER001", "target_collection": "Library", "reason": "demo"}],
                "file_after_import": [{"bib_key": "multi", "doi": "10.0000/a", "target_collection": "Library"}],
                "import_standalone_pdfs": [{"pdf_path": "unused", "target_collection": "Library"}]}
        js = audit.generate_zotero_js(plan)
        # No Zotero process, filesystem paths, user content, or network in the fixture.
        before = """
const assert = require("node:assert/strict");
const saves = [];
function mock(k) {
  return {key:k, isRegularItem:()=>true, getField:()=>"10.0000/a",
          getCollections:()=>[], addToCollection:id=>saves.push([k,id]), saveTx:async()=>{}};
}
const Zotero = { Libraries:{userLibraryID:1}, Collections:{getByLibrary:()=>[{name:"Library",id:9}]},
  Items:{getAll:async()=>[mock("PAPER001"), mock("PAPER002")],
         getByLibraryAndKeyAsync:async (id,k)=>mock(k)} };
(async()=>{
  const result = JSON.parse(await (async()=>{
"""
        for dry in (True, False):
            after = """
  })());
  assert.equal(result.summary.skipped, 1);
  assert.deepEqual(saves, result.DRY_RUN ? [] : [["PAPER001",9]]);
})().catch(err=>{ console.error(err); process.exitCode=1; });
"""
            code = js if dry else js.replace("const DRY_RUN = true;", "const DRY_RUN = false;")
            res = subprocess.run(["node", "-"], input=before + code + after, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_colliding_rules_are_not_silently_applied(self):
        root = self.base / "pdfs"
        root.mkdir()
        (root / "sample.pdf").write_bytes(b"fake")
        rules = self.base / "rules.json"
        rules.write_text('{"by_pdf_filename":{"sample.pdf":'
                         '{"attach_to_key":"PAPER002","zotero_key":"PAPER001"}}}')
        p = subprocess.run(self.command + ["--rules", rules, "--pdf-root", root], capture_output=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(self.out.exists())

    def test_chinese_title_is_only_a_clue(self):
        self.db.execute("UPDATE itemDataValues SET value='图像缩放' WHERE valueID=1")
        self.db.commit()
        self.snapshot = list(self.db.iterdump())
        bib = self.base / "input.bib"
        bib.write_text("@article{chinese,title={图像缩放},doi={10.0000/z}}", encoding="utf-8")
        report = self.run_audit("--bib", bib)
        self.assertEqual(report["manual_review"]["bib_keys"], ["chinese"])
        self.assertEqual(report["actions"]["file_after_import"], [])
