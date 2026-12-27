"""Small BibTeX/BibLaTeX reader for local project exports, not a TeX evaluator."""
import re
from pathlib import Path


def norm_doi(value):
    text = (value or "").strip().lower()
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text).rstrip(".,; ")


def _end(text, pos, opener):
    """Find a balanced value or outer entry, respecting braces and escapes."""
    braces, in_quote = 0, opener == '"'
    i = pos + 1
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            braces += 1
        elif c == "}" and braces:
            braces -= 1
        elif not braces:
            if opener == '"' and c == '"':
                return i
            if opener == "(" and c == '"':
                in_quote = not in_quote
            if not in_quote and ((opener == "{" and c == "}") or (opener == "(" and c == ")")):
                return i
        i += 1
    raise ValueError("unclosed BibTeX value or entry")


def _fields(body, key):
    result = {}
    pos = 0
    while pos < len(body):
        if body[pos].isspace() or body[pos] == ",":
            pos += 1
            continue
        if body[pos] == "%":
            pos = (body + "\n").index("\n", pos) + 1
            continue
        match = re.compile(r"([\w.-]+)\s*=\s*").match(body, pos)
        if not match:
            raise ValueError(f"{key}: expected a field; export literal BibTeX values")
        name = match[1].lower()
        pos = match.end()
        if name in result or pos == len(body):
            raise ValueError(f"{key}: empty or repeated field {name}")
        if body[pos] in '{"':
            end = _end(body, pos, body[pos])
            value = body[pos + 1:end]
            pos = end + 1
        else:
            match = re.compile(r"[^,#\s]+").match(body, pos)
            if not match:
                raise ValueError(f"{key}: unsupported value for {name}")
            value = match[0]
            pos = match.end()
        result[name] = " ".join(value.split())
    return result


def parse_bib(bib_path):
    """Read literal braces, quotes, parentheses and nested markup. Never expand macros."""
    text = Path(bib_path).read_text(encoding="utf-8-sig")
    header = re.compile(r"(?m)^[ \t]*@([\w-]+)\s*([({])")
    pos, seen, entries = 0, set(), []
    while True:
        m = header.search(text, pos)
        if not m:
            break
        end = _end(text, m.end() - 1, m[2])
        pos = end + 1
        etype = m[1].lower()
        if etype in {"comment", "preamble", "string"}:
            continue
        key, comma, body = text[m.end():end].partition(",")
        key = key.strip()
        if not comma or not key or re.search(r"[\s{}()]", key):
            raise ValueError(f"invalid BibTeX entry near offset {m.start()}")
        if key in seen:
            raise ValueError(f"duplicate citekey: {key}")
        seen.add(key)
        values = _fields(body, key)
        entries.append({
            "key": key, "type": etype,
            "title": re.sub(r"[{}]", "", values.get("title", "")),
            "doi": norm_doi(values.get("doi", "")),
            "year": values.get("year") or values.get("date", "")[:4],
            "author": values.get("author", ""),
            "venue": (values.get("journal") or values.get("journaltitle") or
                      values.get("booktitle") or values.get("howpublished", "")),
            "raw": text[m.start():pos].strip(),
        })
    return entries
