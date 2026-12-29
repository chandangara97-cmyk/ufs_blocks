import json, os
from refine import refine_pdf
from scan_bridge import pages as scan_pages
from extract import extract
from match import make_matcher
import base
from asi.filler import fill
from asi.audit import audit
from asi.scrutiny import scrutiny
from asi.derive_pl import derive_pl, reconcile_to_book

ENTRIES  = json.load(open("data/entries.json"))
BLOCKCHK = json.load(open("data/blockChecks.json"))

def run(path, unit=None, book_pl=None, scale=1, refine=True, reorder=None):
    if refine:
        path = refine_pdf(path, reorder=reorder) if path.lower().endswith(".pdf") else path
    pages = scan_pages(path)
    ext = extract(pages)
    rules, source = base.load()
    match = make_matcher(BLOCKCHK, "data/synonyms.json", rules["synonyms"])
    place = base.placer(rules)
    kept = []
    for r in ext["pl_rows"]:
        hit = match(r["particulars"])
        if hit: r["destination"] = hit["item"]
        else:
            rule = place(r["particulars"])
            if rule and rule[0] == "skip":
                ext["skipped"] += 1; continue
            if rule: r["destination"] = rule[1]
        kept.append(r)
    ext["pl_rows"] = kept
    V = {}
    def bs_code(label):
        return (match(label) or {}).get("item")
    f = fill(unit or os.path.basename(path), V, ENTRIES, bs_code,
             ext["pl_rows"], ext["bs"], notes=ext["notes"], meta=ext["meta"])
    a = audit(unit or "", V, ext["pl_rows"], BLOCKCHK, [], [])
    s = scrutiny(V)
    d = derive_pl(V)
    rec = reconcile_to_book(d, book_pl or {}, unit or "", scale) if book_pl else None
    return {"unit": unit, "refined_pdf": path, "pages": len(pages),
            "extracted": ext, "fill": f, "V": V, "audit": a,
            "scrutiny": s, "derived": d, "base": rules, "source": source, "reconcile": rec}