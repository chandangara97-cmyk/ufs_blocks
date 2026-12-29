import json, os
from refine import refine_pdf
from scan_bridge import pages as scan_pages
from extract import extract
from match import make_matcher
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
    match = make_matcher(BLOCKCHK, "data/synonyms.json")
    for r in ext["pl_rows"]:
        hit = match(r["particulars"])
        if hit: r["destination"] = hit["item"]
    V = {}
    def bs_code(label):
        return (match(label) or {}).get("item")
    f = fill(unit or os.path.basename(path), V, ENTRIES, bs_code,
             ext["pl_rows"], ext["bs"], notes=ext["notes"])
    a = audit(unit or "", V, ext["pl_rows"], BLOCKCHK, [], [])
    s = scrutiny(V)
    d = derive_pl(V)
    rec = reconcile_to_book(d, book_pl or {}, unit or "", scale) if book_pl else None
    return {"unit": unit, "refined_pdf": path, "pages": len(pages),
            "extracted": ext, "fill": f, "V": V, "audit": a,
            "scrutiny": s, "derived": d, "reconcile": rec}