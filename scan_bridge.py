"""
scan_bridge.py — bridge to the EXISTING, WORKING mineru_scan.py.
Does NOT modify, wrap, reimplement or re-parse mineru_scan.
"""
import mineru_scan   # untouched

def pages(path):
    return mineru_scan.scan(path)

def as_text(pages_):
    out = []
    for pg in pages_ or []:
        for b in (pg if isinstance(pg, list) else [pg]):
            if isinstance(b, dict):
                if b.get("text"):        out.append(str(b["text"]))
                elif b.get("cells"):     out.append(" | ".join(
                    " ".join(map(str,r)) if isinstance(r,list) else str(r) for r in b["cells"]))
                elif b.get("table_body"):out.append(str(b["table_body"]))
            elif isinstance(b, list):
                out.append(" | ".join(
                    " ".join(map(str,r)) if isinstance(r,list) else str(r) for r in b))
    return "\n".join(out)