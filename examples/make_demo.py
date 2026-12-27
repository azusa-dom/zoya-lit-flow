#!/usr/bin/env python3
"""Build a small made-up Zotero library to try zoya-lit-flow on. Your own Zotero is not touched.

Usage: python3 examples/make_demo.py [folder]    (default: demo)

Every paper, author and DOI here is invented; 10.5555 is the prefix Crossref keeps for examples.
"""
import json
import sqlite3
import sys
from pathlib import Path

INBOX, SURVEYS, METHODS, LOOSE = "文献/00_待核对", "文献/01_综述", "文献/02_方法", "随手存"

# key, collection, title, first author, year, DOI, PDF, annotations, notes
PAPERS = [
    ("SURVEY01", SURVEYS, "A constructed survey of phantom motion tracking", "Amber", 2021, "10.5555/demo.2021.001", True, 2, 0),
    ("SURVEY02", INBOX, "A constructed survey of phantom motion tracking", "Amber", 2021, "10.5555/demo.2021.001", False, 0, 0),
    ("NOPDF001", METHODS, "Constructed benchmarks for synthetic tagging grids", "Birch", 2020, "10.5555/demo.2020.002", False, 0, 0),
    ("HASPDF01", INBOX, "Constructed benchmarks for synthetic tagging grids", "Birch", 2020, "10.5555/demo.2020.002", True, 0, 0),
    ("NOTED001", INBOX, "A constructed survey of phantom motion tracking", "Amber", 2021, "10.5555/demo.2021.001", False, 0, 1),
    ("PREPRINT", METHODS, "Constructed strain recovery from simulated cine images", "Cedar", 2022, "10.48550/arXiv.0000.00001", True, 0, 0),
    ("JOURNAL1", LOOSE, "Constructed strain recovery from simulated cine images", "Cedar", 2023, "10.5555/demo.2023.003", True, 0, 0),
    ("NODOI001", METHODS, "Constructed noise models for digital phantoms", "Dahlia", 2019, "", True, 0, 0),
    ("CHINESE1", METHODS, "合成心肌运动数据的构造方法", "示例", 2020, "", True, 0, 0),
    ("SAMENAME", INBOX, "合成心肌运动数据的构造方法", "另例", 2023, "", True, 0, 0),
    ("TRIAGE01", INBOX, "A constructed review of error propagation in toy models", "Elm", 2024, "10.5555/demo.2024.004", True, 0, 0),
]

BIB = """@article{amber2021,
  title = {A constructed survey of phantom motion tracking},
  author = {Amber, A.}, year = {2021}, doi = {10.5555/demo.2021.001}
}

@article{cedar2023,
  title = {Constructed strain recovery from simulated cine images},
  author = {Cedar, C.}, year = {2023}, doi = {10.5555/demo.2023.003}
}

@article{dahlia2019,
  title = {Constructed noise models for digital phantoms},
  author = {Dahlia, D.}, year = {2019}, doi = {10.5555/demo.2019.005}
}

@article{shili2020,
  title = {合成心肌运动数据的构造方法},
  author = {示例, 甲}, year = {2020}
}

@article{fern2024,
  title = {A constructed pipeline whose PDF is on disk but not in Zotero},
  author = {Fern, F.}, year = {2024}, doi = {10.5555/demo.2024.006}
}

@article{grove2025,
  title = {A constructed paper cited in the draft and saved nowhere},
  author = {Grove, G.}, year = {2025}, doi = {10.5555/demo.2025.007}
}
"""

RULES = {"keyword_rules": [{"collection": SURVEYS, "patterns": ["review", "survey"]}]}

SCHEMA = """
CREATE TABLE libraries (libraryID INTEGER PRIMARY KEY, type TEXT);
CREATE TABLE collections (collectionID INTEGER PRIMARY KEY, collectionName TEXT, parentCollectionID INT, key TEXT, libraryID INT);
CREATE TABLE deletedCollections (collectionID INTEGER PRIMARY KEY);
CREATE TABLE itemTypes (itemTypeID INTEGER PRIMARY KEY, typeName TEXT);
CREATE TABLE items (itemID INTEGER PRIMARY KEY, itemTypeID INT, dateAdded TEXT, dateModified TEXT, key TEXT, libraryID INT);
CREATE TABLE deletedItems (itemID INTEGER PRIMARY KEY);
CREATE TABLE fields (fieldID INTEGER PRIMARY KEY, fieldName TEXT);
CREATE TABLE itemData (itemID INT, fieldID INT, valueID INT);
CREATE TABLE itemDataValues (valueID INTEGER PRIMARY KEY, value TEXT);
CREATE TABLE creators (creatorID INTEGER PRIMARY KEY, firstName TEXT, lastName TEXT);
CREATE TABLE itemCreators (itemID INT, creatorID INT, orderIndex INT);
CREATE TABLE collectionItems (collectionID INT, itemID INT);
CREATE TABLE tags (tagID INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE itemTags (itemID INT, tagID INT);
CREATE TABLE itemAttachments (itemID INTEGER PRIMARY KEY, parentItemID INT, contentType TEXT, path TEXT);
CREATE TABLE itemAnnotations (itemID INTEGER PRIMARY KEY, parentItemID INT);
CREATE TABLE itemNotes (itemID INTEGER PRIMARY KEY, parentItemID INT);
INSERT INTO libraries VALUES (1, 'user');
INSERT INTO itemTypes VALUES (1, 'journalArticle'), (2, 'attachment'), (3, 'note'), (4, 'annotation');
INSERT INTO fields VALUES (1, 'title'), (2, 'DOI'), (3, 'date');
"""


def build(root):
    root = Path(root)
    if root.exists():
        raise SystemExit(f"{root} already exists. Delete it or pass another folder name.")
    zotero, pdfs = root / "zotero", root / "pdfs"
    zotero.mkdir(parents=True)
    db = sqlite3.connect(zotero / "zotero.sqlite")
    db.executescript(SCHEMA)

    def add(table, *row):
        return db.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", row).lastrowid

    def item(kind, key):
        return add("items", None, kind, "2026-01-01", "2026-01-01", key, 1)

    collections = {}
    for path in ("文献", INBOX, SURVEYS, METHODS, LOOSE):
        parent, _, name = path.rpartition("/")
        collections[path] = add("collections", None, name, collections.get(parent), f"COL{len(collections):05}", 1)

    for n, (key, collection, title, author, year, doi, pdf, annotations, notes) in enumerate(PAPERS):
        paper = item(1, key)
        add("collectionItems", collections[collection], paper)
        add("itemCreators", paper, add("creators", None, "", author), 0)
        for field, value in ((1, title), (2, doi), (3, str(year))):
            if value:
                add("itemData", paper, field, add("itemDataValues", None, value))
        if pdf:
            name = f"{author} - {year}.pdf"
            attachment = item(2, f"PDF{n:05}")
            add("itemAttachments", attachment, paper, "application/pdf", f"storage:{name}")
            (zotero / "storage" / f"PDF{n:05}").mkdir(parents=True)
            (zotero / "storage" / f"PDF{n:05}" / name).write_text(f"%PDF-1.4 demo {key}\n")
            for a in range(annotations):
                add("itemAnnotations", item(4, f"ANN{n:02}{a:03}"), attachment)
        for a in range(notes):
            add("itemNotes", item(3, f"NOTE{n:02}{a:02}"), paper)
    db.commit()
    db.close()

    # The local folder holds one paper Zotero has under another file name, and one it lacks
    for folder, name, content in (
        ("01_综述", "renamed copy of the survey.pdf", "%PDF-1.4 demo SURVEY01\n"),
        ("02_方法", "fern2024_constructed_pipeline.pdf", "%PDF-1.4 demo FERN\n"),
    ):
        (pdfs / folder).mkdir(parents=True)
        (pdfs / folder / name).write_text(content)
    (root / "references.bib").write_text(BIB, encoding="utf-8")
    (root / "rules.json").write_text(json.dumps(RULES, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "demo"
    build(target)
    print(f"Demo library written to {target}/ ({len(PAPERS)} made-up papers)")
