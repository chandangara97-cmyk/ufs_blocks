import re
def norm(s): return " ".join(str(s).lower().split())

def build(blockchecks):
    idx = {}
    for blk in "CDEFGHIJ":
        for line in blockchecks.get(blk, "").splitlines():
            m = re.search(
                r'(.+?)\s+(Fixed Asset|Manufacturing|Current Asset|Current Liability|'
                r'P & L Account|Liability Side|Capital Account)[^\n]*?\s([C-J])\s(\d+(?:\.\d+)?[ivx]*)',
                line)
            if m: idx[norm(m.group(1))] = f"{m.group(3)}_{m.group(4)}"
    return idx