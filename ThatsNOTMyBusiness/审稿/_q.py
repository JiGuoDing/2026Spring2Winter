import io, sys, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from pypdf import PdfReader
p = r"20261127-DSE-审稿\DSE-2026-22\DSEJ-D-26-00526.pdf"
r = PdfReader(p)
terms = ["painting", "weather", "enterprise folks", "wireless sensor", "pupils", "Republic of China"]
for i, pg in enumerate(r.pages, 1):
    t = (pg.extract_text() or "").replace("\n", " ")
    t = re.sub(r"\s+", " ", t)
    for term in terms:
        for m in re.finditer(term, t, re.I):
            s = max(0, m.start()-320); e = min(len(t), m.end()+320)
            print(f"--- p{i} [{term}] ---")
            print("..." + t[s:e] + "...")
            print()
