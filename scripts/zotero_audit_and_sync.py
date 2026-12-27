#!/usr/bin/env python3
"""Personal-library audit only. Export a non-deleting, preview-first Zotero plan.

Read a SQLite snapshot through the backup API. Only human-confirmed changes
inside Zotero can mutate the library. Never treat an equal title as a DOI.
"""

import argparse
import csv
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from collections import defaultdict
from datetime import datetime

if __package__:
    from .bibliography import norm_doi, parse_bib
else:
    from bibliography import norm_doi, parse_bib


def norm_title(s: str) -> str:
    s = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", s or "")
    s = re.sub(r"[{}]", "", s)
    return "".join(c for c in s.lower() if c.isalnum())


def distinctive(title_key: str) -> bool:
    """Long enough to compare on the title alone; a Chinese character counts for more than a letter."""
    return len(title_key) > (7 if re.search(r"[\u3400-\u9fff]", title_key) else 15)


def is_preprint_doi(doi: str) -> bool:
    d = norm_doi(doi)
    return any(
        p in d
        for p in ("arxiv", "10.1101/", "10.31219/", "10.21203/", "10.20944/", "10.48550/")
    )


def md5_file(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_zotero_snapshot(zotero_dir: str, hash_pdfs: bool = False):
    db = Path(zotero_dir).expanduser().resolve() / "zotero.sqlite"
    if not db.is_file():
        raise FileNotFoundError(db)
    deadline = time.monotonic() + 60

    def progress(status, remaining, total):
        if time.monotonic() > deadline:
            raise TimeoutError("the snapshot timed out; quit Zotero and retry")

    # A private temporary SQLite DB; backup includes committed WAL frames.
    with closing(sqlite3.connect("")) as conn:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=3)) as source:
            source.execute("PRAGMA query_only=ON")
            source.backup(conn, pages=1024, progress=progress, sleep=0.1)
        conn.execute("PRAGMA query_only=ON")
        cur = conn.cursor()
        libraries = cur.execute("SELECT libraryID FROM libraries WHERE type='user'").fetchall()
        if len(libraries) != 1:
            raise ValueError("Expected exactly one personal library, not a group or feed.")
        library_id = libraries[0][0]

        cur.execute(
            """
            SELECT c.collectionID, c.collectionName, c.parentCollectionID, c.key
            FROM collections c
            LEFT JOIN deletedCollections dc ON c.collectionID = dc.collectionID
            WHERE dc.collectionID IS NULL AND c.libraryID = ?
            """, (library_id,)
        )
        col_raw = {
            r[0]: {"id": r[0], "name": r[1], "parent": r[2], "key": r[3]}
            for r in cur.fetchall()
        }

        def col_path(cid):
            parts, seen = [], set()
            while cid and cid in col_raw and cid not in seen:
                seen.add(cid)
                parts.append(col_raw[cid]["name"])
                cid = col_raw[cid]["parent"]
            return "/".join(reversed(parts))

        col_paths = {cid: col_path(cid) for cid in col_raw}
        col_key_by_path = {col_paths[cid]: col_raw[cid]["key"] for cid in col_raw}
        if len(col_key_by_path) != len(col_paths) or any("/" in c["name"] for c in col_raw.values()):
            raise ValueError("Ambiguous collection paths. Resolve duplicate names or slashes first.")

        cur.execute("SELECT itemTypeID, typeName FROM itemTypes")
        type_map = dict(cur.fetchall())
        exclude_types = {
            k for k, v in type_map.items() if v in ("attachment", "note", "annotation")
        }

        cur.execute(
            """
            SELECT i.itemID, i.key, i.itemTypeID, i.dateAdded, i.dateModified
            FROM items i
            LEFT JOIN deletedItems d ON i.itemID = d.itemID
            WHERE d.itemID IS NULL AND i.libraryID = ?
            """, (library_id,)
        )
        items = {}
        for iid, key, tid, da, dm in cur.fetchall():
            if tid in exclude_types:
                continue
            items[iid] = {
                "itemID": iid,
                "key": key,
                "type": type_map[tid],
                "dateAdded": da,
                "dateModified": dm,
                "fields": {},
                "cols": [],
                "has_pdf": False,
                "pdfs": [],
                "ann_count": 0,
                "note_count": 0,
            }

        cur.execute(
            """
            SELECT id.itemID, f.fieldName, idv.value
            FROM itemData id
            JOIN fields f ON id.fieldID = f.fieldID
            JOIN itemDataValues idv ON id.valueID = idv.valueID
            JOIN items owner ON id.itemID = owner.itemID
            WHERE owner.libraryID = ? AND f.fieldName IN ('title', 'date', 'DOI', 'publicationTitle')
            """, (library_id,)
        )
        for iid, fn, val in cur.fetchall():
            if iid in items:
                items[iid]["fields"][fn] = val

        cur.execute("""SELECT ci.itemID, ci.collectionID FROM collectionItems ci
                       JOIN items i ON ci.itemID = i.itemID WHERE i.libraryID = ?""", (library_id,))
        for iid, cid in cur.fetchall():
            if iid in items and cid in col_paths:
                items[iid]["cols"].append(col_paths[cid])

        cur.execute(
            """
            SELECT ia.itemID, i.key, ia.parentItemID, ia.contentType, ia.path
            FROM itemAttachments ia
            JOIN items i ON ia.itemID = i.itemID
            LEFT JOIN deletedItems d ON ia.itemID = d.itemID
            WHERE ia.parentItemID IS NOT NULL AND d.itemID IS NULL AND i.libraryID = ?
            """, (library_id,)
        )
        att_to_parent = {}
        for aid, akey, pid, ct, path in cur.fetchall():
            if pid in items and (
                ct == "application/pdf" or (path and path.lower().endswith(".pdf"))
            ):
                items[pid]["has_pdf"] = True
                att_to_parent[aid] = pid
                fname = (
                    path.split("storage:", 1)[-1]
                    if path and path.startswith("storage:")
                    else os.path.basename(path or "")
                )
                real_path = (
                    os.path.join(zotero_dir, "storage", akey, fname)
                    if path and path.startswith("storage:")
                    else (path or "")
                )
                md5 = (
                    md5_file(real_path)
                    if hash_pdfs and real_path and os.path.isfile(real_path)
                    else ""
                )
                items[pid]["pdfs"].append(
                    {"att_key": akey, "fname": fname, "path": real_path, "md5": md5}
                )

        cur.execute(
            """
            SELECT ia.parentItemID, COUNT(*)
            FROM itemAnnotations ia
            LEFT JOIN deletedItems d ON ia.itemID = d.itemID
            JOIN items i ON ia.itemID = i.itemID
            WHERE d.itemID IS NULL AND i.libraryID = ?
            GROUP BY ia.parentItemID
            """, (library_id,)
        )
        for aid, cnt in cur.fetchall():
            pid = att_to_parent.get(aid)
            if pid in items:
                items[pid]["ann_count"] += cnt

        cur.execute(
            """
            SELECT n.parentItemID, COUNT(*)
            FROM itemNotes n
            LEFT JOIN deletedItems d ON n.itemID = d.itemID
            JOIN items i ON n.itemID = i.itemID
            WHERE n.parentItemID IS NOT NULL AND d.itemID IS NULL AND i.libraryID = ?
            GROUP BY n.parentItemID
            """, (library_id,)
        )
        for pid, cnt in cur.fetchall():
            if pid in items:
                items[pid]["note_count"] += cnt

        return items, col_key_by_path


def scan_pdf_root(pdf_root: str):
    """Scan direct PDFs at pdf_root and inside numbered subfolders (e.g. 00_xxx .. 99_xxx)."""
    pdfs = []
    for entry in sorted(os.listdir(pdf_root)):
        full = os.path.join(pdf_root, entry)
        if os.path.isfile(full) and entry.lower().endswith(".pdf"):
            pdfs.append(
                {
                    "folder": "(root)",
                    "filename": entry,
                    "path": full,
                    "md5": md5_file(full),
                }
            )
        elif os.path.isdir(full) and re.match(r"^\d\d_", entry):
            for fn in sorted(os.listdir(full)):
                fp = os.path.join(full, fn)
                if os.path.isfile(fp) and fn.lower().endswith(".pdf"):
                    pdfs.append(
                        {
                            "folder": entry,
                            "filename": fn,
                            "path": fp,
                            "md5": md5_file(fp),
                        }
                    )
    return pdfs


def classify_item(title: str, venue: str, etype: str, key: str, rules: dict, default_col: str, *, key_type="bib"):
    if not rules:
        return default_col
    if key_type == "bib" and key and key in rules.get("by_bib_key", {}):
        return rules["by_bib_key"][key]
    if key_type == "zotero" and key and key in rules.get("by_zotero_key", {}):
        return rules["by_zotero_key"][key]

    hay = f"{title} {venue} {etype}".lower()
    for rule in rules.get("keyword_rules", []):
        if any(re.search(p, hay, re.I) for p in rule.get("patterns", [])):
            return rule["collection"]
    return rules.get("default_collection", default_col)


def generate_zotero_js(actions: dict) -> str:
    payload_json = json.dumps(actions, ensure_ascii=False, indent=2)
    return f"""// Auto-generated by zoya-lit-flow ({datetime.now().strftime('%Y-%m-%d %H:%M')})
// Run inside Zotero: Tools -> Developer -> Run JavaScript
// Step 1: Keep DRY_RUN = true and click Run to preview all planned changes.
// Step 2: Review the plan manually. Writes are per item; back up first.

const ALLOW_PDF_IMPORTS = false; // separate opt-in; don't reuse an old import plan
const DRY_RUN = true;
const ACTIONS = {payload_json};

async function run() {{
  const libraryID = Zotero.Libraries.userLibraryID;
  const log = [];
  const summary = {{
    createdCollections: 0,
    linkedToCollections: 0,
    filedImportedByBib: 0,
    attachedLocalPDFs: 0,
    importedStandalonePDFs: 0,
    taggedCandidates: 0,
    skipped: 0
  }};

  const allCols = Zotero.Collections.getByLibrary(libraryID, true);
  const colById = new Map(allCols.map(c => [c.id, c]));
  function getColPath(col) {{
    const parts = [];
    let cur = col;
    const seen = new Set();
    while (cur && !seen.has(cur.id)) {{
      seen.add(cur.id);
      parts.unshift(cur.name);
      cur = cur.parentID ? colById.get(cur.parentID) : null;
    }}
    return parts.join("/");
  }}
  const colByPath = new Map();
  for (const c of allCols) {{
    const path = getColPath(c);
    if (c.name.includes("/") || colByPath.has(path)) throw new Error("Ambiguous collection: " + path);
    colByPath.set(path, c);
  }}

  async function ensureCollection(path) {{
    if (!path) return null;
    if (colByPath.has(path)) return colByPath.get(path);
    const parts = path.split("/");
    let parent = null;
    let acc = "";
    for (const part of parts) {{
      acc = acc ? acc + "/" + part : part;
      if (colByPath.has(acc)) {{
        parent = colByPath.get(acc);
        continue;
      }}
      log.push((DRY_RUN ? "[DRY] Create collection: " : "[CREATE] Collection: ") + acc);
      summary.createdCollections++;
      if (!DRY_RUN) {{
        const nc = new Zotero.Collection({{ libraryID, name: part, parentID: parent ? parent.id : false }});
        await nc.saveTx();
        colById.set(nc.id, nc);
        colByPath.set(acc, nc);
        parent = nc;
      }} else {{
        parent = {{ id: -1, name: part }};
        colByPath.set(acc, parent);
      }}
    }}
    return parent;
  }}

  // Only add memberships. Duplicate removal and DOI suggestions are report-only.
  for (const op of (ACTIONS.link_to_collection || [])) {{
    const item = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.key);
    if (!item || item.deleted || !item.isRegularItem()) continue;
    const targetCol = await ensureCollection(op.target_collection);
    if (!targetCol) continue;
    const alreadyIn = targetCol.id > 0 && item.getCollections().includes(targetCol.id);
    if (!alreadyIn) {{
      log.push((DRY_RUN ? "[DRY] Link " : "[LINK] ") + op.key + " -> " + op.target_collection + " (" + op.reason + ")");
      summary.linkedToCollections++;
      if (!DRY_RUN) {{
        item.addToCollection(targetCol.id);
        await item.saveTx();
      }}
    }}
  }}

  // Match imported entries only on a single DOI hit in the current personal library.
  function normDoi(s) {{ return (s || "").trim().toLowerCase().replace(/^(https?:\\/\\/(dx\\.)?doi\\.org\\/|doi:\\s*)/, "").replace(/[.,;\\s]+$/, ""); }}
  const allItems = await Zotero.Items.getAll(libraryID, true, false);
  const byDoi = new Map();
  for (const it of allItems) {{
    if (it.deleted || !it.isRegularItem()) continue;
    const d = normDoi(it.getField("DOI"));
    if (d) {{ if (!byDoi.has(d)) byDoi.set(d, []); byDoi.get(d).push(it); }}
  }}

  async function itemHasPdfNamed(item, filename) {{
    for (const attID of item.getAttachments()) {{
      const att = await Zotero.Items.getAsync(attID);
      if (att && att.isPDFAttachment()) {{
        const p = (att.attachmentPath || "").toLowerCase();
        if (!filename || p.endsWith(filename.toLowerCase())) return true;
      }}
    }}
    return false;
  }}

  for (const op of (ACTIONS.file_after_import || [])) {{
    const candidates = byDoi.get(normDoi(op.doi)) || [];
    if (candidates.length !== 1) {{
      log.push("[SKIP] Missing or ambiguous DOI for " + op.bib_key);
      summary.skipped++;
      continue;
    }}
    const targetCol = await ensureCollection(op.target_collection);
    for (const it of candidates) {{
      if (targetCol && !it.getCollections().includes(targetCol.id)) {{
        log.push((DRY_RUN ? "[DRY] File imported " : "[FILE] ") + it.key + " [" + op.bib_key + "] -> " + op.target_collection);
        summary.filedImportedByBib++;
        if (!DRY_RUN) {{
          it.addToCollection(targetCol.id);
          await it.saveTx();
        }}
      }}
    }}
  }}

  // Attach specific local PDFs (e.g. supplements) to existing Zotero keys
  if (!ALLOW_PDF_IMPORTS && ((ACTIONS.attach_pdfs_to_existing || []).length ||
      (ACTIONS.import_standalone_pdfs || []).length)) {{
    log.push("[SKIP] PDF imports disabled. Review paths separately before enabling.");
  }}
  for (const op of (ALLOW_PDF_IMPORTS && ACTIONS.attach_pdfs_to_existing || [])) {{
    const item = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.parent_key);
    if (!item || item.deleted || !item.isRegularItem()) continue;
    const fname = op.filename;
    if (await itemHasPdfNamed(item, fname)) continue;
    log.push((DRY_RUN ? "[DRY] Attach PDF " : "[ATTACH] ") + fname + " -> " + op.parent_key);
    summary.attachedLocalPDFs++;
    if (!DRY_RUN) {{
      await Zotero.Attachments.importFromFile({{ file: op.pdf_path, libraryID, parentItemID: item.id }});
    }}
  }}

  // Import standalone local PDFs (not in .bib and not yet in Zotero) into target collections
  for (const op of (ALLOW_PDF_IMPORTS && ACTIONS.import_standalone_pdfs || [])) {{
    const targetCol = await ensureCollection(op.target_collection);
    log.push((DRY_RUN ? "[DRY] Import standalone PDF " : "[IMPORT-PDF] ") + op.filename + " -> " + op.target_collection);
    summary.importedStandalonePDFs++;
    if (!DRY_RUN) {{
      await Zotero.Attachments.importFromFile({{
        file: op.pdf_path,
        libraryID,
        collections: targetCol && targetCol.id > 0 ? [targetCol.id] : []
      }});
    }}
  }}

  // Tag watchlist / candidate items
  for (const op of (ACTIONS.tag_items || [])) {{
    const item = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.key);
    if (!item || item.deleted || !item.isRegularItem()) continue;
    if (!item.hasTag(op.tag)) {{
      log.push((DRY_RUN ? "[DRY] Tag " : "[TAG] ") + op.key + " += #" + op.tag);
      summary.taggedCandidates++;
      if (!DRY_RUN) {{
        item.addTag(op.tag);
        await item.saveTx();
      }}
    }}
  }}

  return JSON.stringify({{ DRY_RUN, summary, actions_count: log.length, log }}, null, 2);
}}

return await run();
"""


def main():
    ap = argparse.ArgumentParser(
        description="zoya-lit-flow: Audit Zotero library and generate a personal-library audit and a reviewable update plan."
    )
    ap.add_argument("--zotero-dir", type=os.path.expanduser, default=os.path.expanduser("~/Zotero"), help="Zotero data directory (default: ~/Zotero)")
    ap.add_argument("--bib", type=os.path.expanduser, default="", help="Optional project references.bib to compare against")
    ap.add_argument("--pdf-root", type=os.path.expanduser, default="", help="Optional authoritative local PDF folder (with 00_..99_ subfolders) to sync into Zotero")
    ap.add_argument("--root-collection", default="文献", help="Primary review root collection prefix (default: 文献)")
    ap.add_argument("--inbox-collection", default="", help="Optional inbox/triage collection path (e.g. 文献/00_待核对)")
    ap.add_argument("--watchlist-collection", default="", help="Optional watchlist collection path to scan for unfiled candidates")
    ap.add_argument("--rules", type=os.path.expanduser, default="", help="Optional JSON classification rules file")
    ap.add_argument("--out-dir", type=os.path.expanduser, required=True, help="New directory for the report, bib and JS plan")
    args = ap.parse_args()

    # A mistyped path must stop here: skipping it would report "0 missing"
    for name, path, valid in [
        ("--zotero-dir", os.path.join(args.zotero_dir, "zotero.sqlite"), os.path.isfile),
        ("--rules", args.rules, os.path.isfile), ("--bib", args.bib, os.path.isfile),
        ("--pdf-root", args.pdf_root, os.path.isdir),
    ]:
        if path and not valid(path):
            ap.error(f"{name}: not found: {path}")
    if os.path.lexists(args.out_dir):
        ap.error("Choose a new --out-dir. Existing outputs will not be replaced.")
    rules = {}
    if args.rules:
        with open(args.rules, "r", encoding="utf-8") as f:
            rules = json.load(f)

    bib_entries = parse_bib(args.bib) if args.bib else []
    if args.bib and not bib_entries:
        ap.error("No BibTeX entries found; check the project export.")
    items, col_key_by_path = read_zotero_snapshot(args.zotero_dir, hash_pdfs=bool(args.pdf_root))
    if args.root_collection not in col_key_by_path:
        tops = ", ".join(sorted(c for c in col_key_by_path if "/" not in c)) or "none"
        print(
            f'Warning: Zotero has no collection "{args.root_collection}", so every item counts as outside it. '
            f"Set --root-collection. Top-level collections: {tops}",
            file=sys.stderr,
        )

    doi_map = defaultdict(list)
    title_map = defaultdict(list)
    z_by_md5 = defaultdict(list)
    z_by_fname = defaultdict(list)
    for v in items.values():
        d = norm_doi(v["fields"].get("DOI"))
        if d:
            doi_map[d].append(v)
        nt = norm_title(v["fields"].get("title"))
        if nt:
            title_map[nt].append(v)
        for p in v["pdfs"]:
            if p["md5"]:
                z_by_md5[p["md5"]].append(v)
            if p["fname"]:
                z_by_fname[p["fname"].lower()].append(v)

    root_prefix = args.root_collection
    default_fallback_col = args.inbox_collection or root_prefix

    def in_root(it):
        return any(c == root_prefix or c.startswith(root_prefix + "/") for c in it["cols"])

    def in_formal_root(it):
        return any(
            c.startswith(root_prefix + "/") and (not args.inbox_collection or c != args.inbox_collection)
            for c in it["cols"]
        )

    # 0. Scan a local PDF folder. Filenames and citekey prefixes are hints only.
    pdf_root_records = []
    pdf_missing_from_zotero = []
    pdf_diff_folder = []
    pdf_outside_root = []
    pdf_review = []
    attach_pdfs_to_existing = []
    import_standalone_pdfs = []

    bib_by_key = {b["key"].lower(): b for b in bib_entries}
    if len(bib_by_key) < len(bib_entries):
        ap.error("Citekeys differ only by case. Resolve them before filename matching.")
    if args.pdf_root:
        pdf_root_records = scan_pdf_root(os.path.abspath(args.pdf_root))
        # Also detect root duplicates (PDF at (root) whose MD5 already exists in a numbered subfolder)
        sub_md5s = {r["md5"] for r in pdf_root_records if r["folder"] != "(root)"}

        for rec in pdf_root_records:
            # Skip root copy if exact MD5 is already inside a numbered subfolder
            if rec["folder"] == "(root)" and rec["md5"] in sub_md5s:
                rec["status"] = "root_dup_in_subfolder"
                continue
            matches = list({z["key"]: z for z in z_by_md5.get(rec["md5"], [])}.values())
            fn_override = rules.get("by_pdf_filename", {}).get(rec["filename"], {})
            if fn_override.get("zotero_key") and fn_override.get("attach_to_key"):
                ap.error("Choose one PDF rule: zotero_key or attach_to_key.")
            explicit = fn_override.get("zotero_key") or fn_override.get("attach_to_key")
            if explicit and not any(v["key"] == explicit for v in items.values()):
                ap.error("PDF rule does not identify an existing personal-library item.")
            if not matches and fn_override.get("zotero_key"):
                matches = [v for v in items.values() if v["key"] == explicit]
            stem = os.path.splitext(rec["filename"])[0].lower()
            by_key = stem in bib_by_key or any(stem.startswith(k + "_") for k in bib_by_key)
            by_name = z_by_fname.get(rec["filename"].lower())
            if len(matches) > 1 or (matches and explicit and matches[0]["key"] != explicit) or (
                not matches and not explicit and (by_name or by_key)
            ):
                rec["status"] = "manual_review"
                pdf_review.append(rec["filename"])
                continue

            expected_col = (
                fn_override.get("collection")
                or (f"{root_prefix}/{rec['folder']}" if rec["folder"] != "(root)" else default_fallback_col)
            )
            if matches:
                all_cols = [c for m in matches for c in m["cols"]]
                if expected_col in all_cols:
                    rec["status"] = "matched_same_folder"
                elif any(in_root(m) for m in matches):
                    rec["status"] = "matched_diff_folder"
                    pdf_diff_folder.append((rec, matches, expected_col))
                else:
                    rec["status"] = "matched_outside_root"
                    pdf_outside_root.append((rec, matches, expected_col))
            else:
                rec["status"] = "missing_from_zotero"
                rec["expected_col"] = expected_col
                rec["override"] = fn_override
                pdf_missing_from_zotero.append(rec)

    # 1. Duplicate DOI & title-only groups (+ possible preprint upgrades)
    dup_doi_groups = []
    seen_keysets = set()
    for d, grp in sorted(doi_map.items()):
        if len(grp) > 1:
            seen_keysets.add(frozenset(x["key"] for x in grp))
            dup_doi_groups.append({"doi": d, "items": grp})

    preprint_upgrades = []
    dup_title_only = []
    for nt, grp in sorted(title_map.items()):
        if distinctive(nt) and len(grp) > 1:
            kset = frozenset(x["key"] for x in grp)
            if any(kset <= s or s <= kset for s in seen_keysets):
                continue
            dup_title_only.append({"title": grp[0]["fields"].get("title", ""), "items": grp})
            pre_in_root = [x for x in grp if in_root(x) and is_preprint_doi(x["fields"].get("DOI", ""))]
            pub_any = [x for x in grp if x["fields"].get("DOI") and not is_preprint_doi(x["fields"].get("DOI", ""))]
            if pre_in_root and pub_any:
                preprint_upgrades.append({"preprint": pre_in_root[0], "published": pub_any[0]})

    # 2. Analyze inbox collection
    inbox_items = [
        v for v in items.values() if args.inbox_collection and args.inbox_collection in v["cols"]
    ]
    inbox_candidates = []
    inbox_to_move = []
    inbox_seen_self = set()

    for v in inbox_items:
        d = norm_doi(v["fields"].get("DOI"))
        nt = norm_title(v["fields"].get("title"))
        matches = []
        if d:
            matches.extend(doi_map.get(d, []))
        if distinctive(nt):
            matches.extend(x for x in title_map.get(nt, [])
                           if not d or not x["fields"].get("DOI") or norm_doi(x["fields"]["DOI"]) == d)
        others = [x for x in {x["key"]: x for x in matches}.values() if x["key"] != v["key"]]
        formal_others = [x for x in others if in_formal_root(x)]
        if formal_others:
            kept = sorted(formal_others, key=lambda x: (-x["ann_count"], -int(x["has_pdf"]), x["dateAdded"]))[0]
            inbox_candidates.append(
                {
                    "key": v["key"],
                    "title": v["fields"].get("title", ""),
                    "ann_count": v["ann_count"],
                    "note_count": v["note_count"],
                    "has_pdf": v["has_pdf"],
                    "kept_key": kept["key"],
                    "kept_ann_count": kept["ann_count"],
                    "kept_note_count": kept["note_count"],
                    "kept_has_pdf": kept["has_pdf"],
                    "kept_col": [c for c in kept["cols"] if c.startswith(root_prefix + "/")][0],
                }
            )
            continue
        inbox_others = [x for x in others if args.inbox_collection in x["cols"]]
        if inbox_others:
            group_sorted = sorted([v] + inbox_others, key=lambda x: (-x["ann_count"], -int(x["has_pdf"]), x["dateAdded"]))
            keeper = group_sorted[0]
            if v["key"] != keeper["key"]:
                inbox_candidates.append(
                    {
                        "key": v["key"],
                        "title": v["fields"].get("title", ""),
                        "ann_count": v["ann_count"],
                        "note_count": v["note_count"],
                        "has_pdf": v["has_pdf"],
                        "kept_key": keeper["key"],
                        "kept_ann_count": keeper["ann_count"],
                        "kept_note_count": keeper["note_count"],
                        "kept_has_pdf": keeper["has_pdf"],
                        "kept_col": args.inbox_collection,
                    }
                )
                continue
            if keeper["key"] in inbox_seen_self:
                continue
            inbox_seen_self.add(keeper["key"])

        target_col = classify_item(
            v["fields"].get("title", ""),
            v["fields"].get("publicationTitle", ""),
            v["type"],
            v["key"],
            rules,
            args.inbox_collection,
            key_type="zotero",
        )
        inbox_to_move.append(
            {
                "key": v["key"],
                "title": v["fields"].get("title", ""),
                "year": (v["fields"].get("date") or "")[:4],
                "doi": v["fields"].get("DOI", ""),
                "target_collection": target_col,
            }
        )

    # 3. Compare project references against the personal library.
    bib_in_root = []
    bib_only_outside = []
    bib_missing = []
    bib_review = []
    bib_by_nt = defaultdict(set)
    for be in bib_entries:
        if be["doi"] and distinctive(norm_title(be["title"])):
            bib_by_nt[norm_title(be["title"])].add(be["doi"])

    for b in bib_entries:
        nt = norm_title(b["title"])
        matches = doi_map.get(b["doi"], []) if b["doi"] else []
        # Same title / different DOI can be a preprint, correction, or different paper.
        if len(matches) > 1 or (not matches and nt in title_map):
            bib_review.append(b["key"])
            continue

        if not matches:
            target_col = classify_item(b["title"], b["venue"], b["type"], b["key"], rules, default_fallback_col)
            bib_missing.append({**b, "target_collection": target_col})
        elif any(in_root(x) for x in matches):
            bib_in_root.append(b)
        else:
            best = sorted(matches, key=lambda x: (-int(x["has_pdf"]), -x["ann_count"], x["dateAdded"]))[0]
            target_col = classify_item(b["title"], b["venue"], b["type"], b["key"], rules, default_fallback_col)
            bib_only_outside.append(
                {
                    "bib_key": b["key"],
                    "title": b["title"],
                    "year": b["year"],
                    "doi": b["doi"],
                    "zotero_key": best["key"],
                    "zotero_cols": best["cols"],
                    "has_pdf": best["has_pdf"],
                    "target_collection": target_col,
                }
            )

    # Attach only if a parent was specified explicitly. Other imports require a separate switch.
    for rec in pdf_missing_from_zotero:
        ov = rec.get("override", {})
        if ov.get("attach_to_key"):
            attach_pdfs_to_existing.append(
                {
                    "parent_key": ov["attach_to_key"],
                    "pdf_path": rec["path"],
                    "filename": rec["filename"],
                }
            )
        else:
            import_standalone_pdfs.append(
                {
                    "pdf_path": rec["path"],
                    "filename": rec["filename"],
                    "target_collection": rec["expected_col"],
                }
            )

    # 4. Items in root missing DOI
    backfill_dois = []
    root_missing_doi = []
    for v in items.values():
        if in_root(v) and not v["fields"].get("DOI"):
            nt = norm_title(v["fields"].get("title"))
            candidates = set(bib_by_nt.get(nt, ()))
            candidates.update(norm_doi(dup["fields"]["DOI"]) for dup in title_map.get(nt, [])
                              if distinctive(nt) and dup["fields"].get("DOI"))
            found_doi = next(iter(candidates)) if len(candidates) == 1 else ""
            rec = {
                "key": v["key"],
                "title": v["fields"].get("title", ""),
                "cols": v["cols"],
                "ann_count": v["ann_count"],
                "doi": found_doi,
            }
            root_missing_doi.append(rec)
            if found_doi:
                backfill_dois.append(rec)

    # 5. Watchlist items not yet in root
    watchlist_candidates = []
    if args.watchlist_collection:
        for v in items.values():
            if args.watchlist_collection in v["cols"]:
                d = norm_doi(v["fields"].get("DOI"))
                nt = norm_title(v["fields"].get("title"))
                copies = (doi_map.get(d, []) if d else []) + (title_map.get(nt, []) if distinctive(nt) else [])
                if not any(in_root(x) for x in copies):
                    target_col = classify_item(
                        v["fields"].get("title", ""),
                        v["fields"].get("publicationTitle", ""),
                        v["type"],
                        v["key"],
                        rules,
                        default_fallback_col,
                        key_type="zotero",
                    )
                    watchlist_candidates.append(
                        {
                            "key": v["key"],
                            "year": (v["fields"].get("date") or "")[:4],
                            "title": v["fields"].get("title", ""),
                            "doi": v["fields"].get("DOI", ""),
                            "has_pdf": v["has_pdf"],
                            "suggested_collection": target_col,
                        }
                    )

    # 6. Personal-library items without a PDF attachment record
    missing_pdfs = [
        {
            "key": v["key"],
            "year": (v["fields"].get("date") or "")[:4],
            "title": v["fields"].get("title", ""),
            "doi": v["fields"].get("DOI", ""),
            "cols": "; ".join(v["cols"]),
            "in_root": in_root(v),
        }
        for v in items.values()
        if not v["has_pdf"]
    ]

    # Build JS actions payload
    link_ops = []
    link_seen = set()
    file_after_import = []
    tag_ops = []

    def add_link(key, target_col, reason):
        sig = (key, target_col)
        if sig in link_seen:
            return
        link_seen.add(sig)
        op = {"key": key, "target_collection": target_col, "reason": reason}
        link_ops.append(op)

    for x in inbox_to_move:
        if x["target_collection"] != args.inbox_collection:
            add_link(
                x["key"],
                x["target_collection"],
                f"triage from {args.inbox_collection}: {x['title'][:45]}",
            )

    # Add memberships for items whose folder in --pdf-root differs from Zotero
    for rec, ms, exp_col in pdf_diff_folder:
        for m in ms:
            cur_wcols = [c for c in m["cols"] if c.startswith(root_prefix + "/")]
            if cur_wcols and exp_col not in cur_wcols:
                add_link(
                    m["key"],
                    exp_col,
                    f"align with pdf-root [{rec['folder']}]",
                )

    for rec, ms, exp_col in pdf_outside_root:
        best = sorted(ms, key=lambda x: (-int(x["has_pdf"]), -x["ann_count"], x["dateAdded"]))[0]
        add_link(best["key"], exp_col, f"present in pdf-root [{rec['folder']}]")

    for x in bib_only_outside:
        add_link(x["zotero_key"], x["target_collection"], f"cited in bib [{x['bib_key']}]")

    # Preprint upgrades need manual review, not automatic tagging.
    for b in bib_missing:
        if not b["doi"]:
            continue
        entry_op = {
            "bib_key": b["key"],
            "doi": b["doi"],
            "title": b["title"],
            "target_collection": b["target_collection"],
        }
        file_after_import.append(entry_op)

    for w in watchlist_candidates:
        if not any(x["zotero_key"] == w["key"] for x in bib_only_outside):
            tag_ops.append({"key": w["key"], "tag": "watchlist_unfiled"})

    js_actions = {
        "inbox_collection": args.inbox_collection,
        "link_to_collection": link_ops,
        "file_after_import": file_after_import,
        "attach_pdfs_to_existing": attach_pdfs_to_existing,
        "import_standalone_pdfs": import_standalone_pdfs,
        "tag_items": tag_ops,
    }

    # The snapshot, paths and candidate tables belong outside version control.
    os.makedirs(args.out_dir, mode=0o700, exist_ok=False)
    # Write 01_missing_from_zotero.bib
    bib_out = os.path.join(args.out_dir, "01_missing_from_zotero.bib")
    with open(bib_out, "w", encoding="utf-8") as f:
        f.write(f"% Generated by zoya-lit-flow ({datetime.now().strftime('%Y-%m-%d %H:%M')}) - {len(bib_missing)} entries missing from Zotero\n\n")
        for b in bib_missing:
            f.write(f"% Suggested Zotero collection: {b['target_collection']}\n")
            f.write(b["raw"] + "\n\n")

    # Write 02_zotero_update.js
    js_out = os.path.join(args.out_dir, "02_zotero_update.js")
    with open(js_out, "w", encoding="utf-8") as f:
        f.write(generate_zotero_js(js_actions))

    # Write missing_pdfs.csv
    csv_out = os.path.join(args.out_dir, "missing_pdfs.csv")
    with open(csv_out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["key", "year", "title", "doi", "cols", "in_root"])
        w.writeheader()
        # Preserve unaltered machine-readable data in JSON, not spreadsheet formulas in CSV.
        for row in missing_pdfs:
            w.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                        else v for k, v in row.items()})

    # Write audit_data.json
    json_out = os.path.join(args.out_dir, "audit_data.json")
    with open(json_out, "w", encoding="utf-8") as f:
        json.dump(
            {
                "generated_at": datetime.now().isoformat(),
                "summary": {
                    "total_zotero_items": len(items),
                    "pdf_root_total": len(pdf_root_records),
                    "pdf_root_missing_from_zotero": len(pdf_missing_from_zotero),
                    "pdf_root_diff_folder": len(pdf_diff_folder),
                    "pdf_root_outside_root": len(pdf_outside_root),
                    "bib_total": len(bib_entries),
                    "bib_in_root": len(bib_in_root),
                    "bib_only_outside_root": len(bib_only_outside),
                    "bib_missing_from_zotero": len(bib_missing),
                    "dup_doi_groups": len(dup_doi_groups),
                    "dup_title_only_groups": len(dup_title_only),
                    "preprint_upgrades": len(preprint_upgrades),
                    "inbox_total": len(inbox_items),
                    "inbox_duplicate_candidates": len(inbox_candidates),
                    "pdf_manual_review": len(pdf_review),
                    "bib_manual_review": len(bib_review),
                    "inbox_to_move": len(inbox_to_move),
                    "missing_pdfs": len(missing_pdfs),
                    "root_missing_doi": len(root_missing_doi),
                    "watchlist_not_in_root": len(watchlist_candidates),
                },
                "actions": js_actions,
                "manual_review": {"pdf_filenames": pdf_review, "bib_keys": bib_review,
                                  "inbox_candidates": inbox_candidates, "doi_suggestions": backfill_dois},
                "watchlist_candidates": watchlist_candidates,
                "missing_pdfs": missing_pdfs,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    # Write 00_zotero_audit_report.md
    md_out = os.path.join(args.out_dir, "00_zotero_audit_report.md")
    lines = [
        f"# Zotero 文献库审计与同步报告（zoya-lit-flow）",
        f"",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- Zotero 数据目录：`{args.zotero_dir}`",
        f"- 本地项目 PDF 目录：`{args.pdf_root or '未指定'}`",
        f"- 对比 BibTeX：`{args.bib or '未指定'}`",
        f"- 目标主目录：`{args.root_collection}`（收件箱：`{args.inbox_collection or '未指定'}`）",
        f"",
        f"## 1. 总体体检指标",
        f"",
        f"| 指标 | 数量 | 说明 |",
        f"|---|---:|---|",
        f"| 个人库有效文献总数 | {len(items)} | 未删除常规条目 |",
        f"| 需人工核验 | {len(bib_review)} 条书目、{len(pdf_review)} 个 PDF | 标题、文件名或多重命中不足以确定归属；见下文 |",
    ]
    if args.pdf_root:
        lines.append(
            f"| 本地最新 PDF 总数 | {len(pdf_root_records)} | 缺失于 Zotero：**{len(pdf_missing_from_zotero)}**；目录不一致：**{len(pdf_diff_folder)}**；仅在库外目录：**{len(pdf_outside_root)}** |"
        )
    if bib_entries:
        lines.append(
            f"| 手稿 `.bib` 总条目 | {len(bib_entries)} | 已在 `{root_prefix}/*`：{len(bib_in_root)}；仅在库外文件夹：{len(bib_only_outside)}；**Zotero 缺失：{len(bib_missing)}** |"
        )
    lines += [
        f"| 重复 DOI 组 | {len(dup_doi_groups)} | 含跨文件夹副本与收件箱副本 |",
        f"| 预印本 → 正式版候选 | {len(preprint_upgrades)} | `{root_prefix}/*` 存预印本，另有非预印本 DOI（待核） |",
        f"| 收件箱待核对 | {len(inbox_items)} | 其中 **{len(inbox_candidates)}** 条为可能重复项（含有批注或笔记的条目），**{len(inbox_to_move)}** 篇待归类 |",
        f"| `{root_prefix}/*` 缺 DOI | {len(root_missing_doi)} | 供核验的 DOI 候选：**{len(backfill_dois)}** 篇 |",
        f"| 个人库缺 PDF 附件记录 | {len(missing_pdfs)} | 详见 `missing_pdfs.csv` |",
    ]
    if args.watchlist_collection:
        lines.append(
            f"| Watchlist 未入 `{root_prefix}/*` | {len(watchlist_candidates)} | 候选标签 #watchlist_unfiled（未执行） |"
        )

    if bib_review or pdf_review:
        dois = {b["key"]: b["doi"] for b in bib_entries}
        lines += ["", "### 待核对（不按这些匹配执行导入或改动）", ""]
        lines += [
            f"- 书目 `{k}`：" + (f"{len(doi_map[dois[k]])} 条记录共用这个 DOI" if dois[k] in doi_map else "只有题名对得上")
            for k in bib_review
        ]
        lines += [f"- 文件 `{name}`：内容不能唯一对应到一条记录" for name in pdf_review]

    if args.pdf_root:
        lines += [
            f"",
            f"## 2. 本地项目 PDF 目录 ↔ Zotero 差异清单",
            f"",
            f"### 2.1 本地目录已有、但未在个人库匹配的 PDF（{len(pdf_missing_from_zotero)} 个）",
            f"",
            f"| 本地目录 | 文件名 | Zotero 同步方式 | 目标目录 |",
            f"|---|---|---|---|",
        ]
        for rec in pdf_missing_from_zotero:
            if rec.get("override", {}).get("attach_to_key"):
                how = f"可选挂接到 `{rec['override']['attach_to_key']}`"
                tcol = rec["expected_col"]
            else:
                how = "独立导入候选（默认关闭）"
                tcol = rec["expected_col"]
            lines.append(f"| `{rec['folder']}` | `{rec['filename']}` | {how} | `{tcol}` |")

        if pdf_diff_folder:
            lines += [
                f"",
                f"### 2.2 已在 Zotero，但所在子目录与本地最新目录不一致（{len(pdf_diff_folder)} 个）",
                f"",
                f"| Zotero Key | Zotero 原目录 | 本地最新目录（目标） | 文件名 |",
                f"|---|---|---|---|",
            ]
            for rec, ms, exp_col in pdf_diff_folder:
                keys = ", ".join(m["key"] for m in ms)
                cur_cols = ", ".join(sorted({c for m in ms for c in m["cols"] if c.startswith(root_prefix)}))
                lines.append(f"| `{keys}` | `{cur_cols}` | `{exp_col}` | `{rec['filename']}` |")

    lines += [
        f"",
        f"## 3. 收件箱 `{args.inbox_collection or 'N/A'}` 清理方案（共 {len(inbox_items)} 篇）",
        f"",
        f"### 3.1 需人工核验的可能重复项，脚本不删除（{len(inbox_candidates)} 篇）",
        f"",
        f"每一格依次是：批注数 / 笔记数 / 有没有 PDF。",
        f"",
        f"| 候选 Key | 候选 | 对照 Key | 对照 | 对照所在目录 | 标题 |",
        f"|---|---|---|---|---|---|",
    ]
    for x in inbox_candidates:
        copy = f"{x['ann_count']} / {x['note_count']} / {'有' if x['has_pdf'] else '缺'}"
        kept = f"{x['kept_ann_count']} / {x['kept_note_count']} / {'有' if x['kept_has_pdf'] else '缺'}"
        lines.append(f"| `{x['key']}` | {copy} | `{x['kept_key']}` | {kept} | `{x['kept_col']}` | {x['title'][:70]} |")

    lines += [
        f"",
        f"### 3.2 待归类或保留确认条目（{len(inbox_to_move)} 篇）",
        f"",
        f"| Key | 年份 | 目标目录 | 标题 |",
        f"|---|---|---|---|",
    ]
    for x in inbox_to_move:
        lines.append(f"| `{x['key']}` | {x['year']} | `{x['target_collection']}` | {x['title'][:75]} |")

    lines += [
        f"",
        f"## 4. 预印本 → 正式发表版候选（同标题，需核对）（{len(preprint_upgrades)} 组）",
        f"",
        f"| 预印本 Key (原目录) | 预印本 DOI | 正式版 Key | 正式版 DOI | 标题 |",
        f"|---|---|---|---|---|",
    ]
    for up in preprint_upgrades:
        p, pub = up["preprint"], up["published"]
        lines.append(
            f"| `{p['key']}` (`{', '.join(p['cols'])}`) | `{p['fields'].get('DOI','')}` | `{pub['key']}` | `{pub['fields'].get('DOI','')}` | {p['fields'].get('title','')[:60]} |"
        )

    lines += [
        f"",
        f"## 5. 手稿 `.bib` 缺失与未归位条目",
        f"",
        f"### 5.1 已在 Zotero 库外目录、只需挂入 `{root_prefix}/*`（{len(bib_only_outside)} 篇）",
        f"",
        f"| BibTeX Key | Zotero Key | 原目录 | 目标目录 | PDF | 标题 |",
        f"|---|---|---|---|---|---|",
    ]
    for x in bib_only_outside:
        lines.append(
            f"| `{x['bib_key']}` | `{x['zotero_key']}` | `{', '.join(x['zotero_cols'])}` | `{x['target_collection']}` | {'有' if x['has_pdf'] else '缺'} | {x['title'][:65]} |"
        )

    lines += [
        f"",
        f"### 5.2 未在个人库匹配、已导出到 `01_missing_from_zotero.bib`（{len(bib_missing)} 篇）",
        f"",
        f"| BibTeX Key | 类型 | DOI | 目标目录 | 本地 PDF 关联 | 标题 |",
        f"|---|---|---|---|---|---|",
    ]
    for b in bib_missing:
        has_local = "另核"
        lines.append(
            f"| `{b['key']}` | `{b['type']}` | `{b['doi']}` | `{b['target_collection']}` | {has_local} | {b['title'][:60]} |"
        )

    lines += [
        f"",
        f"## 6. `{root_prefix}/*` 缺 DOI 回填清单（{len(root_missing_doi)} 篇）",
        f"",
        f"| Key | 所在目录 | 批注数 | 候选 DOI | 标题 |",
        f"|---|---|---:|---|---|",
    ]
    for x in root_missing_doi:
        lines.append(
            f"| `{x['key']}` | `{', '.join(x['cols'])}` | {x['ann_count']} | `{x['doi'] or '手稿自身/需人工确认'}` | {x['title'][:65]} |"
        )

    if watchlist_candidates:
        lines += [
            f"",
            f"## 7. Watchlist 中尚未进入 `{root_prefix}/*` 的候选文献（{len(watchlist_candidates)} 篇）",
            f"",
            f"| Key | 年份 | PDF | 建议预分类 | 标题 |",
            f"|---|---|---|---|---|",
        ]
        for w in sorted(watchlist_candidates, key=lambda r: (r["year"] or "0000"), reverse=True):
            lines.append(
                f"| `{w['key']}` | {w['year']} | {'有' if w['has_pdf'] else '缺'} | `{w['suggested_collection']}` | {w['title'][:70]} |"
            )


    lines += [
        "",
        "## 8. 人工确认后再操作",
        "",
        "1. 本报告仅针对 Zotero 个人库。核对同标题、重复项、附件内容和 DOI 建议。脚本不删条目、不移除原分类、不补写 DOI。",
        "2. 如需导入缺失书目，先检查 BibTeX 原文及 file 字段，备份后在 Zotero 手动导入。无 DOI 的条目需手动归类。",
        "3. 使用 Zotero 的 Run JavaScript 预览生成脚本。DRY_RUN=true 不写入；附件导入另需 ALLOW_PDF_IMPORTS=true。务必先预览同一设置，再决定是否执行。",
        "   变更按条保存，可能部分完成。不要重复使用旧计划；执行后重新审计。云同步可能向其他设备传播变更。",
    ]

    with open(md_out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"Done! Wrote zoya-lit-flow audit bundle to: {args.out_dir}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, re.error) as exc:
        sys.exit(f"Audit stopped: {exc}. Check input files and Zotero schema; do not apply partial outputs.")
