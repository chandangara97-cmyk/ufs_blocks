"""
extract.py — reads mineru_scan output AS-IS.
Shapes (same as test_scanner_adapter.py):
  {'type':'text','page_idx':n,'text':...}
  {'type':'table','page_idx':n,'table_body':'<table>…'}
  {'cells':[...]}
"""
import re, unicodedata
_NUM = re.compile(r'^(?:-?[\d,]+(?:\.\d+)?|\([\d,]+(?:\.\d+)?\))$')

def _cells_from_html(html):
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.S | re.I)
    out = []
    for r in rows:
        cs = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S | re.I)
        out.append([re.sub(r'<[^>]+>', '', c).strip() for c in cs])
    return out

def _to_rows(page):
    page = page if isinstance(page, list) else [page]
    for b in page:
        if isinstance(b, dict):
            if b.get("cells"):        yield b["cells"]
            elif b.get("table_body"): yield from _cells_from_html(b["table_body"])
        elif isinstance(b, list):
            yield b

def _split_row(cells):
    """Return [name, value cells...]. The name is the first cell holding real words,
    so serial numbers and blank first columns are skipped."""
    cells = [unicodedata.normalize("NFKC", str(c)).strip() for c in cells]
    if len(cells) == 1:     # text line: peel trailing amounts off the end
        parts, tail = cells[0].split(), []
        while parts and (_NUM.match(parts[-1]) or parts[-1] in ("-", "\u2013")):
            tail.insert(0, parts.pop())
        cells = [" ".join(parts)] + tail
    for i, c in enumerate(cells):
        name = re.sub(r'^\s*(?:(?:\([a-z0-9]{1,4}\)|[a-z0-9]{1,4}[).])\s*)+', '', c, flags=re.I)
        name = re.sub(r'^\s*(?:[IVX]{1,5}|\d{1,2})\.?\s+', '', name).strip(" :-")
        if re.search(r'[^\W\d_]{3}', name) and not re.fullmatch(r'[IVXivx]+', name):
            return [name] + cells[i+1:]
    return None

def _amounts(cells):
    """(current year, previous year). Indian statements print current year first."""
    found = [str(c).strip().replace(" ", "") for c in (cells or [])[1:]]
    found = ["0" if x in ("-", "\u2013") else x for x in found]
    found = [s for s in found if _NUM.match(s)]
    if len(found) > 1 and re.fullmatch(r"\d{1,2}", found[0]):   # note number
        found = found[1:]
    vals = [-float(s[1:-1].replace(",", "")) if s.startswith("(")
            else float(s.replace(",", "")) for s in found[-2:]]
    if not vals:
        return None, None
    return vals[0], (vals[1] if len(vals) > 1 else None)

PL_WORDS = ("revenue","income","expenses","materials consumed","employee","depreciation",
            "finance cost","profit","loss","inventories","wages","salary","interest",
            "insurance","rent","repair","freight","power","fuel","consumable","bonus")
BS_WORDS = ("share capital","reserves","borrowings","payable","receivable","inventories",
            "cash","loans","advances","provisions","property","plant","intangible",
            "work in progress","investment")

def _code_in(cells):
    for c in cells or []:
        m = re.fullmatch(r'([A-J])[_\s]?(\d+)(?:[_\s]?([a-z]+))?', str(c).strip())
        if m:
            return f"{m.group(1)}_{m.group(2)}" + (f"_{m.group(3)}" if m.group(3) else "")
    return None

# page furniture, headings, signatures, ageing / related-party lines
_JUNK = re.compile(r"^page\b|membership no|\bm\.\s?no\b|\bdin no|for the year ended|\bas at 3|^notes to|"
                   r"^balance sheet|^statement of profit|^cash flow|undisputed|^ageing|\((?:kmp|relative)\)", re.I)
# real lines with no ASI item: totals whose detail is in the notes, tax, equity, non-operating
_NOT_ASI = re.compile(r"^(?:add:?\s*|less:?\s*)?(?:profit (?:before|after) tax|profit for the year|current tax|"
                      r"deferred tax|earlier year tax|earning|net profit|share capital|reserves and surplus|"
                      r"other expenses$|expenses$|employee benefits? expenses?$|cost of materials? consumed$|"
                      r"net cost of material|inventories$|charity|corporate social|fine (?:&|and) penalty|"
                      r"preliminary exp|amount written off|weighted average|timing difference|opening balance of deferred)", re.I)

def extract(pages):
    pl_rows, bs, notes, raw = [], {}, {}, []
    skipped, cash_flow = 0, False
    for pg in pages or []:
        bl = pg if isinstance(pg, list) else [pg]
        ptxt = " ".join(str(b.get("text") or " ".join(map(str, b.get("cells") or [])))
                        for b in bl if isinstance(b, dict)).lower()
        is_pl = "profit" in ptxt or "statement of profit" in ptxt
        is_bs = "balance sheet" in ptxt
        for row in _to_rows(pg):
            cells = [str(c).strip() for c in row]
            raw.extend(cells)
            code = _code_in(cells)
            cells = _split_row(cells) if cells else None
            if not cells: continue
            label, low = cells[0], cells[0].lower()
            # cash flow rows repeat or restate other statements: never add them
            if "cash flow statement" in low: cash_flow = True
            elif re.match(r"notes to|balance sheet|statement of profit", low): cash_flow = False
            if cash_flow or _JUNK.search(label) or _NOT_ASI.search(label):
                skipped += 1; continue
            amt, prev = _amounts(cells)
            if code and amt is not None:
                notes[code] = amt
            elif amt is not None and not is_bs and (is_pl or any(w in low for w in PL_WORDS)):
                pl_rows.append({"particulars": label, "amount": amt,
                                "prev": prev, "key": None, "destination": None})
            elif amt is not None and (is_bs or any(w in low for w in BS_WORDS)):
                bs[label] = (amt, prev)
            elif amt is not None:      # no keyword: still show it for matching
                pl_rows.append({"particulars": label, "amount": amt,
                                "prev": prev, "key": None, "destination": None})
    text = " ".join(raw).lower()
    unit = next((f for p, f in ((r"in (?:lakh|lac)s?\b", 100000), (r"in crores?\b", 10000000),
                 (r"in thousands?\b", 1000)) if re.search(p, text)), 1)
    if unit != 1:
        up = lambda x: None if x is None else round(x * unit, 2)
        for r in pl_rows:
            r["amount"], r["prev"] = up(r["amount"]), up(r["prev"])
        bs = {k: (up(a), up(b)) for k, (a, b) in bs.items()}
    return {"unit_factor": unit, "pl_rows": pl_rows, "bs": bs, "notes": notes, "raw_cells": raw, "skipped": skipped}