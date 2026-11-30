import io, sys, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from pypdf import PdfReader
r = PdfReader(r"20261127-DSE-审稿\DSE-2026-22\DSEJ-D-26-00526.pdf")
terms = ["wireless sensor", "sensor", "painting", "weather", "enterprise folks", "pupils"]
total = {t: 0 for t in terms}
for i, pg in enumerate(r.pages, 1):
    t = re.sub(r"\s+", " ", (pg.extract_text() or ""))
    hits = []
    for term in terms:
        n = len(re.findall(term, t, re.I))
        if n:
            hits.append(f"{term}={n}")
    if hits:
        print(f"p{i}: " + ", ".join(hits))
        for term in terms:
            total[term] += len(re.findall(term, t, re.I))
print("TOTAL:", total)
eq = re.findall(r"\((\d{1,2})\)", re.sub(r"\s+"," ", " ".join((p.extract_text() or "") for p in r.pages)))
print("MAX_EQ_TOKEN:", max(int(x) for x in eq))
