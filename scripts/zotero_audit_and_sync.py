#!/usr/bin/env python3
"""
zoya-lit-flow: Safe, read-only Zotero library auditor and sync-bundle generator.

Never modifies ~/Zotero/zotero.sqlite directly. Instead:
1. Copies zotero.sqlite (+wal/+shm) to a temp dir for lock-free read-only inspection.
2. Detects exact DOI duplicates, title duplicates, preprint-vs-published pairs,
   inbox duplicates, missing PDFs/DOIs/abstracts, and protects any item with
   PDF annotations or notes.
3. Optionally compares Zotero against:
   - a project's references.bib (--bib), and/or
   - an authoritative local PDF folder tree (--pdf-root, e.g. iCloud 文献/).
4. Generates:
   - 00_zotero_audit_report.md   (human-readable audit & action plan)
   - 01_missing_from_zotero.bib  (BibTeX entries missing from Zotero, ready to import)
   - 02_zotero_update.js         (official Zotero Developer JS Runner script with DRY_RUN;
                                  supports filing, DOI backfill, safe inbox dedup, tagging,
                                  and automatic local PDF attachment via Zotero API)
   - missing_pdfs.csv            (CSV for open-access PDF lookup)
   - audit_data.json             (full machine-readable audit)
"""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from collections import defaultdict
from datetime import datetime


def norm_doi(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = s.rstrip(".,; ")
    return s


def norm_title(s: str) -> str:
    s = re.sub(r"[{}]", "", s or "")
    s = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", s)
    return re.sub(r"[^a-z0-9\u3400-\u9fff]+", "", s.lower())


def distinctive(title_key: str) -> bool:
    """Long enough to match on the title alone; a Chinese character counts for more than a letter."""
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


def parse_bib(bib_path: str):
    with open(bib_path, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()

    raw_entries = re.split(r"\n(?=@\w+\s*\{)", txt)
    entries = []
    for e in raw_entries:
        e_strip = e.strip()
        m = re.match(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", e_strip)
        if not m:
            continue
        etype, key = m.group(1).lower(), m.group(2).strip()
        if etype in ("comment", "preamble", "string"):
            continue

        def getf(name):
            fm = re.search(rf"(?<![A-Za-z0-9_-]){name}\s*=\s*", e_strip, re.I)
            if not fm:
                return ""
            pos = fm.end()
            if pos >= len(e_strip):
                return ""
            ch = e_strip[pos]
            if ch == "{":
                depth = 0
                start = pos + 1
                i = pos
                while i < len(e_strip):
                    if e_strip[i] == "{":
                        depth += 1
                    elif e_strip[i] == "}":
                        depth -= 1
                        if depth == 0:
                            return re.sub(r"\s+", " ", e_strip[start:i].strip())
                    i += 1
                return ""
            elif ch == '"':
                m2 = re.match(r'"((?:[^"\\]|\\.)*)"', e_strip[pos:], re.S)
                return re.sub(r"\s+", " ", m2.group(1).strip()) if m2 else ""
            else:
                m2 = re.match(r"([^,\s}]+)", e_strip[pos:])
                return m2.group(1).strip() if m2 else ""

        title = re.sub(r"[{}]", "", getf("title"))
        doi = norm_doi(getf("doi"))
        year = getf("year")
        author = getf("author")
        journal = getf("journal") or getf("booktitle") or getf("howpublished")
        entries.append(
            {
                "key": key,
                "type": etype,
                "title": title,
                "doi": doi,
                "year": year,
                "author": author,
                "venue": journal,
                "raw": e_strip,
            }
        )
    return entries


def read_zotero_snapshot(zotero_dir: str, hash_pdfs: bool = False):
    tmp = tempfile.mkdtemp(prefix="zot_workflow_")
    try:
        for fn in ("zotero.sqlite", "zotero.sqlite-wal", "zotero.sqlite-shm"):
            src = os.path.join(zotero_dir, fn)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(tmp, fn))

        conn = sqlite3.connect(os.path.join(tmp, "zotero.sqlite"))
        cur = conn.cursor()

        cur.execute(
            """
            SELECT c.collectionID, c.collectionName, c.parentCollectionID, c.key
            FROM collections c
            LEFT JOIN deletedCollections dc ON c.collectionID = dc.collectionID
            WHERE dc.collectionID IS NULL
            """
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
            WHERE d.itemID IS NULL
            """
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
                "creators": [],
                "cols": [],
                "tags": [],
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
            """
        )
        for iid, fn, val in cur.fetchall():
            if iid in items:
                items[iid]["fields"][fn] = val

        cur.execute(
            """
            SELECT ic.itemID, c.lastName, c.firstName
            FROM itemCreators ic
            JOIN creators c ON ic.creatorID = c.creatorID
            ORDER BY ic.itemID, ic.orderIndex
            """
        )
        for iid, ln, fn in cur.fetchall():
            if iid in items:
                items[iid]["creators"].append(f"{ln}, {fn}".strip(", "))

        cur.execute("SELECT itemID, collectionID FROM collectionItems")
        for iid, cid in cur.fetchall():
            if iid in items and cid in col_paths:
                items[iid]["cols"].append(col_paths[cid])

        cur.execute(
            """
            SELECT it.itemID, t.name
            FROM itemTags it
            JOIN tags t ON it.tagID = t.tagID
            """
        )
        for iid, tname in cur.fetchall():
            if iid in items:
                items[iid]["tags"].append(tname)

        cur.execute(
            """
            SELECT ia.itemID, i.key, ia.parentItemID, ia.contentType, ia.path
            FROM itemAttachments ia
            JOIN items i ON ia.itemID = i.itemID
            LEFT JOIN deletedItems d ON ia.itemID = d.itemID
            WHERE ia.parentItemID IS NOT NULL AND d.itemID IS NULL
            """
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

        try:
            cur.execute(
                """
                SELECT ia.parentItemID, COUNT(*)
                FROM itemAnnotations ia
                LEFT JOIN deletedItems d ON ia.itemID = d.itemID
                WHERE d.itemID IS NULL
                GROUP BY ia.parentItemID
                """
            )
            for aid, cnt in cur.fetchall():
                pid = att_to_parent.get(aid)
                if pid in items:
                    items[pid]["ann_count"] += cnt
        except Exception:
            pass

        try:
            cur.execute(
                """
                SELECT n.parentItemID, COUNT(*)
                FROM itemNotes n
                LEFT JOIN deletedItems d ON n.itemID = d.itemID
                WHERE n.parentItemID IS NOT NULL AND d.itemID IS NULL
                GROUP BY n.parentItemID
                """
            )
            for pid, cnt in cur.fetchall():
                if pid in items:
                    items[pid]["note_count"] += cnt
        except Exception:
            pass

        conn.close()
        return items, col_key_by_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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


def classify_item(title: str, venue: str, etype: str, key: str, rules: dict, default_col: str):
    if not rules:
        return default_col
    if key and key in rules.get("by_bib_key", {}):
        return rules["by_bib_key"][key]
    if key and key in rules.get("by_zotero_key", {}):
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
// Step 2: Change DRY_RUN = false and click Run to apply safely via official Zotero APIs.

const DRY_RUN = true;
const ACTIONS = {payload_json};

async function run() {{
  const libraryID = Zotero.Libraries.userLibraryID;
  const log = [];
  const summary = {{
    createdCollections: 0,
    backfilledDOIs: 0,
    removedFromInbox: 0,
    linkedToCollections: 0,
    filedImportedByBib: 0,
    attachedLocalPDFs: 0,
    importedStandalonePDFs: 0,
    taggedCandidates: 0,
    skippedProtected: 0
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
  for (const c of allCols) colByPath.set(getColPath(c), c);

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

  // 1. Ensure target collections exist
  for (const path of (ACTIONS.ensure_collections || [])) {{
    await ensureCollection(path);
  }}

  // 2. Backfill missing DOIs
  for (const op of (ACTIONS.backfill_dois || [])) {{
    const item = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.key);
    if (!item) continue;
    const curDoi = (item.getField("DOI") || "").trim();
    if (!curDoi && op.doi) {{
      log.push((DRY_RUN ? "[DRY] Set DOI " : "[DOI] ") + op.key + " -> " + op.doi + " (" + op.title.slice(0, 50) + ")");
      summary.backfilledDOIs++;
      if (!DRY_RUN) {{
        item.setField("DOI", op.doi);
        await item.saveTx();
      }}
    }}
  }}

  // 3. Remove zero-annotation duplicate items from inbox collection
  for (const op of (ACTIONS.clean_inbox_duplicates || [])) {{
    const item = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.key);
    if (!item) continue;
    const notes = item.getNotes();
    let annCount = 0;
    for (const attID of item.getAttachments()) {{
      const att = await Zotero.Items.getAsync(attID);
      if (att && att.isPDFAttachment()) annCount += att.getAnnotations().length;
    }}
    if (notes.length > 0 || annCount > 0) {{
      log.push("[SKIP-PROTECTED] " + op.key + " has notes/annotations (" + notes.length + "/" + annCount + ")");
      summary.skippedProtected++;
      continue;
    }}
    const kept = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.kept_key);
    if (!kept || kept.deleted || (await itemHasPdfNamed(item, "") && !(await itemHasPdfNamed(kept, "")))) {{
      log.push("[SKIP-PROTECTED] " + op.key + ": " + op.kept_key + " is gone or has no PDF");
      summary.skippedProtected++;
      continue;
    }}
    log.push((DRY_RUN ? "[DRY] Trash inbox duplicate: " : "[TRASH] ") + op.key + " (kept " + op.kept_key + " in " + op.kept_col + ")");
    summary.removedFromInbox++;
    if (!DRY_RUN) {{
      item.deleted = true;
      await item.saveTx();
    }}
  }}

  // 4. Move / link existing items into target collections
  for (const op of (ACTIONS.link_to_collection || [])) {{
    const item = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.key);
    if (!item) continue;
    const targetCol = await ensureCollection(op.target_collection);
    if (!targetCol) continue;
    const alreadyIn = targetCol.id > 0 && item.getCollections().includes(targetCol.id);
    const shouldRemove = op.remove_from_collection && colByPath.has(op.remove_from_collection) && item.getCollections().includes(colByPath.get(op.remove_from_collection).id);
    if (!alreadyIn || shouldRemove) {{
      log.push((DRY_RUN ? "[DRY] Link/Move " : "[LINK] ") + op.key + " -> " + op.target_collection + " (" + op.reason + ")");
      summary.linkedToCollections++;
      if (!DRY_RUN) {{
        if (!alreadyIn) item.addToCollection(targetCol.id);
        if (shouldRemove) item.removeFromCollection(colByPath.get(op.remove_from_collection).id);
        await item.saveTx();
      }}
    }}
  }}

  // 5. File newly imported items (matched by DOI or normalized title) & attach matched local PDFs
  function normDoi(s) {{ return (s || "").trim().toLowerCase().replace(/^https?:\\/\\/(dx\\.)?doi\\.org\\//, "").replace(/[.,;\\s]+$/, ""); }}
  function normTitle(s) {{ return (s || "").toLowerCase().replace(/[^a-z0-9\\u3400-\\u9fff]+/g, ""); }}

  const allItems = await Zotero.Items.getAll(libraryID, true, false);
  const byDoi = new Map();
  const byTitle = new Map();
  for (const it of allItems) {{
    if (!it.isRegularItem()) continue;
    const d = normDoi(it.getField("DOI"));
    const t = normTitle(it.getField("title"));
    if (d) {{ if (!byDoi.has(d)) byDoi.set(d, []); byDoi.get(d).push(it); }}
    if (t.length > (/[\\u3400-\\u9fff]/.test(t) ? 7 : 12)) {{ if (!byTitle.has(t)) byTitle.set(t, []); byTitle.get(t).push(it); }}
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
    const candidates = (op.doi && byDoi.get(normDoi(op.doi))) || (op.title && byTitle.get(normTitle(op.title))) || [];
    if (candidates.length === 0) continue;
    const targetCol = await ensureCollection(op.target_collection);
    for (const it of candidates) {{
      if (targetCol && targetCol.id > 0 && !it.getCollections().includes(targetCol.id)) {{
        log.push((DRY_RUN ? "[DRY] File imported " : "[FILE] ") + it.key + " [" + op.bib_key + "] -> " + op.target_collection);
        summary.filedImportedByBib++;
        if (!DRY_RUN) {{
          it.addToCollection(targetCol.id);
          await it.saveTx();
        }}
      }}
      if (op.pdf_path && !(await itemHasPdfNamed(it, ""))) {{
        log.push((DRY_RUN ? "[DRY] Attach PDF to " : "[ATTACH] ") + it.key + " <- " + op.pdf_path);
        summary.attachedLocalPDFs++;
        if (!DRY_RUN) {{
          await Zotero.Attachments.importFromFile({{ file: op.pdf_path, libraryID, parentItemID: it.id }});
        }}
      }}
    }}
  }}

  // 6. Attach specific local PDFs (e.g. supplements) to existing Zotero keys
  for (const op of (ACTIONS.attach_pdfs_to_existing || [])) {{
    const item = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.parent_key);
    if (!item) continue;
    const fname = op.pdf_path.split("/").pop();
    if (await itemHasPdfNamed(item, fname)) continue;
    log.push((DRY_RUN ? "[DRY] Attach PDF " : "[ATTACH] ") + fname + " -> " + op.parent_key);
    summary.attachedLocalPDFs++;
    if (!DRY_RUN) {{
      await Zotero.Attachments.importFromFile({{ file: op.pdf_path, libraryID, parentItemID: item.id }});
    }}
  }}

  // 7. Import standalone local PDFs (not in .bib and not yet in Zotero) into target collections
  for (const op of (ACTIONS.import_standalone_pdfs || [])) {{
    const targetCol = await ensureCollection(op.target_collection);
    log.push((DRY_RUN ? "[DRY] Import standalone PDF " : "[IMPORT-PDF] ") + op.filename + " -> " + op.target_collection);
    summary.importedStandalonePDFs++;
    if (!DRY_RUN) {{
      const att = await Zotero.Attachments.importFromFile({{
        file: op.pdf_path,
        libraryID,
        collections: targetCol && targetCol.id > 0 ? [targetCol.id] : []
      }});
      try {{
        await Zotero.RecognizeDocument.autoRecognizeItems([att]);
      }} catch (e) {{
        log.push("[NOTE] Auto-recognize skipped for " + op.filename + ": " + e);
      }}
    }}
  }}

  // 8. Tag watchlist / candidate items
  for (const op of (ACTIONS.tag_items || [])) {{
    const item = await Zotero.Items.getByLibraryAndKeyAsync(libraryID, op.key);
    if (!item) continue;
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
        description="zoya-lit-flow: Audit Zotero library and generate a safe sync bundle."
    )
    ap.add_argument("--zotero-dir", type=os.path.expanduser, default=os.path.expanduser("~/Zotero"), help="Zotero data directory (default: ~/Zotero)")
    ap.add_argument("--bib", type=os.path.expanduser, default="", help="Optional project references.bib to compare against")
    ap.add_argument("--pdf-root", type=os.path.expanduser, default="", help="Optional authoritative local PDF folder (with 00_..99_ subfolders) to sync into Zotero")
    ap.add_argument("--root-collection", default="文献", help="Primary review root collection prefix (default: 文献)")
    ap.add_argument("--inbox-collection", default="", help="Optional inbox/triage collection path (e.g. 文献/00_待核对)")
    ap.add_argument("--watchlist-collection", default="", help="Optional watchlist collection path to scan for unfiled candidates")
    ap.add_argument("--rules", type=os.path.expanduser, default="", help="Optional JSON classification rules file")
    ap.add_argument("--out-dir", type=os.path.expanduser, required=True, help="Output directory for report, bib, and JS updater")
    args = ap.parse_args()

    # A mistyped path must stop here: skipping it would report "0 missing"
    for flag, path, found in (
        ("--zotero-dir", os.path.join(args.zotero_dir, "zotero.sqlite"), os.path.isfile),
        ("--bib", args.bib, os.path.isfile),
        ("--rules", args.rules, os.path.isfile),
        ("--pdf-root", args.pdf_root, os.path.isdir),
    ):
        if path and not found(path):
            ap.error(f"{flag}: not found: {path}")
    if args.pdf_root:
        args.pdf_root = os.path.abspath(args.pdf_root)  # Zotero attaches files by absolute path

    os.makedirs(args.out_dir, exist_ok=True)
    rules = {}
    if args.rules:
        with open(args.rules, "r", encoding="utf-8") as f:
            rules = json.load(f)

    items, col_key_by_path = read_zotero_snapshot(args.zotero_dir, hash_pdfs=bool(args.pdf_root))
    bib_entries = parse_bib(args.bib) if args.bib else []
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
        if distinctive(nt):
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

    # 0. Optional --pdf-root scan (local folder as latest ground truth)
    pdf_root_records = []
    pdf_by_bibkey = {}
    pdf_missing_from_zotero = []
    pdf_diff_folder = []
    pdf_outside_root = []
    pdf_root_matched_zkeys = set()
    attach_pdfs_to_existing = []
    import_standalone_pdfs = []

    bib_by_key = {b["key"].lower(): b for b in bib_entries}
    if args.pdf_root:
        pdf_root_records = scan_pdf_root(args.pdf_root)
        # Index local PDFs by leading bibkey token (e.g. aletras1999_Aletras_1999_...pdf)
        for rec in pdf_root_records:
            prefix = rec["filename"].split("_", 1)[0].lower()
            if prefix in bib_by_key and "supplement" not in rec["filename"].lower():
                pdf_by_bibkey[prefix] = rec

        # Also detect root duplicates (PDF at (root) whose MD5 already exists in a numbered subfolder)
        sub_md5s = {r["md5"] for r in pdf_root_records if r["folder"] != "(root)"}

        for rec in pdf_root_records:
            # Skip root copy if exact MD5 is already inside a numbered subfolder
            if rec["folder"] == "(root)" and rec["md5"] in sub_md5s:
                rec["status"] = "root_dup_in_subfolder"
                continue
            matches = []
            if rec["md5"] in z_by_md5:
                matches.extend(z_by_md5[rec["md5"]])
            if rec["filename"].lower() in z_by_fname:
                matches.extend(z_by_fname[rec["filename"].lower()])
            # Check explicit filename rule override (e.g. root PDFs mapped to a bib_key or zotero key)
            fn_override = rules.get("by_pdf_filename", {}).get(rec["filename"], {})
            if not matches and fn_override.get("zotero_key"):
                for v in items.values():
                    if v["key"] == fn_override["zotero_key"]:
                        matches.append(v)
            # Fallback: if leading filename token matches a bib_key in references.bib,
            # check whether that bib entry is already in Zotero by DOI or normalized title
            if not matches:
                prefix = rec["filename"].split("_", 1)[0].lower()
                if prefix in bib_by_key and "supplement" not in rec["filename"].lower():
                    be = bib_by_key[prefix]
                    if be["doi"] and be["doi"] in doi_map:
                        matches.extend(doi_map[be["doi"]])
                    bnt = norm_title(be["title"])
                    if distinctive(bnt) and bnt in title_map:
                        matches.extend(title_map[bnt])
            matches = list({z["key"]: z for z in matches}.values())

            expected_col = (
                fn_override.get("collection")
                or (f"{root_prefix}/{rec['folder']}" if rec["folder"] != "(root)" else default_fallback_col)
            )
            if matches:
                for m in matches:
                    pdf_root_matched_zkeys.add(m["key"])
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

    # 1. Duplicate DOI & title-only groups (+ preprint upgrades)
    dup_doi_groups = []
    seen_keysets = set()
    for d, grp in sorted(doi_map.items()):
        if len(grp) > 1:
            seen_keysets.add(frozenset(x["key"] for x in grp))
            dup_doi_groups.append({"doi": d, "items": grp})

    preprint_upgrades = []
    dup_title_only = []
    for nt, grp in sorted(title_map.items()):
        if len(grp) > 1:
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
    inbox_clean_dups = []
    inbox_protected = []
    inbox_to_move = []
    inbox_seen_self = set()

    def first_author(x):
        return x["creators"][0].split(",")[0].strip().lower() if x["creators"] else ""

    def add_inbox_dup(v, kept, kept_col):
        """List a duplicate for the trash, unless deleting it could lose something."""
        doi = norm_doi(v["fields"].get("DOI"))
        same_doi = doi and doi == norm_doi(kept["fields"].get("DOI"))
        authors = {first_author(v), first_author(kept)} - {""}
        reason = (
            "有批注" if v["ann_count"]
            else "有笔记" if v["note_count"]
            else "保留的那份没有 PDF" if v["has_pdf"] and not kept["has_pdf"]
            else "标题相同，第一作者不同" if not same_doi and len(authors) > 1
            else ""
        )
        (inbox_protected if reason else inbox_clean_dups).append(
            {
                "key": v["key"],
                "title": v["fields"].get("title", ""),
                "ann_count": v["ann_count"],
                "note_count": v["note_count"],
                "kept_key": kept["key"],
                "kept_col": kept_col,
                "reason": reason,
            }
        )

    for v in inbox_items:
        d = norm_doi(v["fields"].get("DOI"))
        nt = norm_title(v["fields"].get("title"))
        matches = []
        if d:
            matches.extend(doi_map.get(d, []))
        if distinctive(nt):
            matches.extend(title_map.get(nt, []))
        others = [x for x in {x["key"]: x for x in matches}.values() if x["key"] != v["key"]]
        formal_others = [x for x in others if in_formal_root(x)]
        if formal_others:
            kept = sorted(formal_others, key=lambda x: (-x["ann_count"], -int(x["has_pdf"]), x["dateAdded"]))[0]
            add_inbox_dup(v, kept, [c for c in kept["cols"] if c.startswith(root_prefix + "/")][0])
            continue
        inbox_others = [x for x in others if args.inbox_collection in x["cols"]]
        if inbox_others:
            group_sorted = sorted([v] + inbox_others, key=lambda x: (-x["ann_count"], -int(x["has_pdf"]), x["dateAdded"]))
            keeper = group_sorted[0]
            if v["key"] != keeper["key"]:
                add_inbox_dup(v, keeper, args.inbox_collection)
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

    # 3. Compare references.bib against Zotero (honoring --pdf-root folder placement if matched!)
    bib_in_root = []
    bib_only_outside = []
    bib_missing = []
    bib_by_nt = {norm_title(b["title"]): b for b in bib_entries if distinctive(norm_title(b["title"]))}
    attached_pdf_paths = set()

    for b in bib_entries:
        nt = norm_title(b["title"])
        matches = []
        if b["doi"] and b["doi"] in doi_map:
            matches.extend(doi_map[b["doi"]])
        if distinctive(nt) and nt in title_map:
            matches.extend(title_map[nt])
        matches = list({x["key"]: x for x in matches}.values())

        # Prefer local pdf-root folder if this bib_key has a classified PDF in --pdf-root
        local_pdf = pdf_by_bibkey.get(b["key"].lower())
        pdf_col = (
            f"{root_prefix}/{local_pdf['folder']}"
            if local_pdf and local_pdf["folder"] != "(root)"
            else ""
        )

        if not matches:
            target_col = pdf_col or classify_item(b["title"], b["venue"], b["type"], b["key"], rules, default_fallback_col)
            pdf_path = local_pdf["path"] if local_pdf else ""
            if pdf_path:
                attached_pdf_paths.add(pdf_path)
            bib_missing.append({**b, "target_collection": target_col, "pdf_path": pdf_path})
        elif any(in_root(x) for x in matches):
            bib_in_root.append(b)
        else:
            best = sorted(matches, key=lambda x: (-int(x["has_pdf"]), -x["ann_count"], x["dateAdded"]))[0]
            target_col = pdf_col or classify_item(b["title"], b["venue"], b["type"], b["key"], rules, default_fallback_col)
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

    # Handle remaining --pdf-root PDFs missing from Zotero that weren't covered by references.bib
    for rec in pdf_missing_from_zotero:
        if rec["path"] in attached_pdf_paths:
            continue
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
            bm = bib_by_nt.get(nt)
            zot_dup_doi = ""
            for dup in title_map.get(nt, []):
                if dup["key"] != v["key"] and dup["fields"].get("DOI"):
                    zot_dup_doi = dup["fields"]["DOI"]
                    break
            found_doi = (bm["doi"] if bm and bm["doi"] else "") or zot_dup_doi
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

    # 6. Missing PDFs across entire library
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
    ensure_cols = set()
    link_ops = []
    link_seen = set()
    file_after_import = []
    tag_ops = []

    def add_link(key, target_col, reason, remove_from=""):
        sig = (key, target_col, remove_from)
        if sig in link_seen:
            return
        link_seen.add(sig)
        ensure_cols.add(target_col)
        op = {"key": key, "target_collection": target_col, "reason": reason}
        if remove_from:
            op["remove_from_collection"] = remove_from
        link_ops.append(op)

    for x in inbox_to_move:
        if x["target_collection"] != args.inbox_collection:
            add_link(
                x["key"],
                x["target_collection"],
                f"triage from {args.inbox_collection}: {x['title'][:45]}",
                remove_from=args.inbox_collection,
            )

    # Move/link items whose folder in --pdf-root differs from Zotero
    for rec, ms, exp_col in pdf_diff_folder:
        for m in ms:
            cur_wcols = [c for c in m["cols"] if c.startswith(root_prefix + "/")]
            if cur_wcols and exp_col not in cur_wcols:
                add_link(
                    m["key"],
                    exp_col,
                    f"align with pdf-root [{rec['folder']}]",
                    remove_from=cur_wcols[0],
                )

    for rec, ms, exp_col in pdf_outside_root:
        best = sorted(ms, key=lambda x: (-int(x["has_pdf"]), -x["ann_count"], x["dateAdded"]))[0]
        add_link(best["key"], exp_col, f"present in pdf-root [{rec['folder']}]")

    for x in bib_only_outside:
        add_link(x["zotero_key"], x["target_collection"], f"cited in bib [{x['bib_key']}]")

    for up in preprint_upgrades:
        pre_cols = [c for c in up["preprint"]["cols"] if c.startswith(root_prefix + "/")]
        if pre_cols:
            add_link(
                up["published"]["key"],
                pre_cols[0],
                f"published version of preprint {up['preprint']['key']}",
            )
            tag_ops.append({"key": up["preprint"]["key"], "tag": "superseded_preprint"})
            tag_ops.append({"key": up["published"]["key"], "tag": "published_upgrade"})

    for b in bib_missing:
        ensure_cols.add(b["target_collection"])
        entry_op = {
            "bib_key": b["key"],
            "doi": b["doi"],
            "title": b["title"],
            "target_collection": b["target_collection"],
        }
        if b.get("pdf_path"):
            entry_op["pdf_path"] = b["pdf_path"]
        file_after_import.append(entry_op)

    for op in import_standalone_pdfs:
        ensure_cols.add(op["target_collection"])

    for w in watchlist_candidates:
        if not any(x["zotero_key"] == w["key"] for x in bib_only_outside):
            tag_ops.append({"key": w["key"], "tag": "watchlist_unfiled_2026"})

    js_actions = {
        "inbox_collection": args.inbox_collection,
        "ensure_collections": sorted(ensure_cols),
        "backfill_dois": [
            {"key": x["key"], "doi": x["doi"], "title": x["title"]} for x in backfill_dois
        ],
        "clean_inbox_duplicates": inbox_clean_dups,
        "link_to_collection": link_ops,
        "file_after_import": file_after_import,
        "attach_pdfs_to_existing": attach_pdfs_to_existing,
        "import_standalone_pdfs": import_standalone_pdfs,
        "tag_items": tag_ops,
    }

    # Write 01_missing_from_zotero.bib
    bib_out = os.path.join(args.out_dir, "01_missing_from_zotero.bib")
    with open(bib_out, "w", encoding="utf-8") as f:
        f.write(f"% Generated by zoya-lit-flow ({datetime.now().strftime('%Y-%m-%d %H:%M')}) - {len(bib_missing)} entries missing from Zotero\n\n")
        for b in bib_missing:
            f.write(f"% Suggested Zotero collection: {b['target_collection']}\n")
            if b.get("pdf_path"):
                f.write(f"% Local PDF ready to auto-attach: {b['pdf_path']}\n")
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
        w.writerows(missing_pdfs)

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
                    "inbox_clean_dups": len(inbox_clean_dups),
                    "inbox_protected": len(inbox_protected),
                    "inbox_to_move": len(inbox_to_move),
                    "missing_pdfs": len(missing_pdfs),
                    "root_missing_doi": len(root_missing_doi),
                    "watchlist_not_in_root": len(watchlist_candidates),
                },
                "actions": js_actions,
                "inbox_protected": inbox_protected,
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
        f"- 本地最新 PDF 目录：`{args.pdf_root or '未指定'}`",
        f"- 对比 BibTeX：`{args.bib or '未指定'}`",
        f"- 目标主目录：`{args.root_collection}`（收件箱：`{args.inbox_collection or '未指定'}`）",
        f"",
        f"## 1. 总体体检指标",
        f"",
        f"| 指标 | 数量 | 说明 |",
        f"|---|---:|---|",
        f"| Zotero 有效文献总数 | {len(items)} | 未删除常规条目 |",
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
        f"| 预印本 → 正式版可升级 | {len(preprint_upgrades)} | `{root_prefix}/*` 存预印本，库内已有正式期刊/会议版 |",
        f"| 收件箱待核对 | {len(inbox_items)} | 其中 **{len(inbox_clean_dups)}** 篇重复副本可清理，**{len(inbox_protected)}** 篇重复但受保护，**{len(inbox_to_move)}** 篇待归类 |",
        f"| `{root_prefix}/*` 缺 DOI | {len(root_missing_doi)} | 可自动回填 DOI：**{len(backfill_dois)}** 篇 |",
        f"| 全库缺 PDF | {len(missing_pdfs)} | 详见 `missing_pdfs.csv` |",
    ]
    if args.watchlist_collection:
        lines.append(
            f"| Watchlist 未入 `{root_prefix}/*` | {len(watchlist_candidates)} | 已打 `#watchlist_unfiled_2026` 标签 |"
        )

    if args.pdf_root:
        lines += [
            f"",
            f"## 2. 本地最新 PDF 目录 ↔ Zotero 差异清单",
            f"",
            f"### 2.1 本地最新目录已有、但 Zotero 完全缺失的 PDF（{len(pdf_missing_from_zotero)} 个）",
            f"",
            f"| 本地目录 | 文件名 | Zotero 同步方式 | 目标目录 |",
            f"|---|---|---|---|",
        ]
        for rec in pdf_missing_from_zotero:
            if rec["path"] in attached_pdf_paths:
                how = "随 `.bib` 导入后自动挂接 PDF"
                tcol = next(
                    (b["target_collection"] for b in bib_missing if b.get("pdf_path") == rec["path"]),
                    rec["expected_col"],
                )
            elif rec.get("override", {}).get("attach_to_key"):
                how = f"作为附件挂接到 `{rec['override']['attach_to_key']}`"
                tcol = rec["expected_col"]
            else:
                how = "脚本直接导入 PDF 并自动识别元数据"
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
        f"### 3.1 可移入回收站的重复副本（无批注、无笔记）（{len(inbox_clean_dups)} 篇）",
        f"",
        f"| 待清理 Key | 保留 Key | 保留所在目录 | 批注数 | 标题 |",
        f"|---|---|---|---:|---|",
    ]
    for x in inbox_clean_dups:
        lines.append(f"| `{x['key']}` | `{x['kept_key']}` | `{x['kept_col']}` | {x['ann_count']} | {x['title'][:70]} |")

    if inbox_protected:
        lines += [
            f"",
            f"重复但不会自动清理，请手动合并（{len(inbox_protected)} 篇）：",
            f"",
            f"| Key | 与它重复的 Key | 保留原因 | 标题 |",
            f"|---|---|---|---|",
        ]
        for x in inbox_protected:
            lines.append(f"| `{x['key']}` | `{x['kept_key']}` | {x['reason']} | {x['title'][:70]} |")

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
        f"## 4. 预印本 → 正式发表版升级清单（{len(preprint_upgrades)} 组）",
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
        f"### 5.2 Zotero 完全缺失、已导出到 `01_missing_from_zotero.bib`（{len(bib_missing)} 篇）",
        f"",
        f"| BibTeX Key | 类型 | DOI | 目标目录 | 本地 PDF 自动挂接 | 标题 |",
        f"|---|---|---|---|---|---|",
    ]
    for b in bib_missing:
        has_local = "✅ 自动挂接" if b.get("pdf_path") else "无本地 PDF"
        lines.append(
            f"| `{b['key']}` | `{b['type']}` | `{b['doi']}` | `{b['target_collection']}` | {has_local} | {b['title'][:60]} |"
        )

    lines += [
        f"",
        f"## 6. `{root_prefix}/*` 缺 DOI 回填清单（{len(root_missing_doi)} 篇）",
        f"",
        f"| Key | 所在目录 | 批注数 | 自动匹配 DOI | 标题 |",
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
        f"",
        f"## {8 if watchlist_candidates else 7}. 安全执行更新的 3 个步骤",
        f"",
        f"1. **启用插件**（只需一次）：在 Zotero 打开 `工具 → 插件`，启用 **Better BibTeX**（如已安装），按需启用 **Zotero MCP Plugin**。",
        f"2. **导入缺失条目**：在 Zotero 点击 `文件 → 导入`，选择 `01_missing_from_zotero.bib`（导入时**取消勾选**“将导入的文件放入新分类”）。",
        f"3. **一键归类、挂接本地 PDF、补 DOI 与清理重复**：在 Zotero 点击 `工具 → 开发者 → Run JavaScript`，粘贴 `02_zotero_update.js`：",
        f"   - 保持 `DRY_RUN = true` 点 **Run** 预览所有变更；",
        f"   - 确认无误后改成 `DRY_RUN = false` 再点 **Run**，通过 Zotero 官方事务 API 安全落库并云同步。",
    ]

    with open(md_out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"Done! Wrote zoya-lit-flow audit bundle to: {args.out_dir}")


if __name__ == "__main__":
    main()
