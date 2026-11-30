import io, sys, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from pypdf import PdfReader
p = r"20261127-DSE-审稿\DSE-2026-22\DSEJ-D-26-00551.pdf"
r = PdfReader(p)
print("PAGES:", len(r.pages))
out=[]
for i, pg in enumerate(r.pages, 1):
    raw = pg.extract_text() or ""
    lines = [ln for ln in raw.splitlines() if not re.fullmatch(r"\s*\d{1,2}\s*", ln)]
    out.append(f"\n===== PAGE {i} =====\n" + "\n".join(lines))
txt = "".join(out)
open("_00551.txt","w",encoding="utf-8").write(txt)
print("CHARS:", len(txt), "LINES:", txt.count(chr(10)))
print(txt[:6500])
