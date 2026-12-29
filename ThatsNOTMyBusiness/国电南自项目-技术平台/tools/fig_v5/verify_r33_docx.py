# -*- coding: utf-8 -*-
"""Round 33 independent automated verification suite for 多租户平台架构设计方案.docx + Fig 4 & Fig 6.

Checks:
1. Original image1/2/3/5 byte-for-byte MD5 match against baseline.
2. Embedded image4 (2400x1579 @ 300 DPI) and image6 (2400x800 @ 300 DPI) match generated PNGs
   and pass v5 A1-A6 checks (canvas/DPI, font sizes & ink heights, zero dark 24x24 blocks,
   palette strictness, margins >= 6 px, zero text overlap, zero arrow-through-text, stroke/arrow spec).
3. XML structure: 6 inline drawings, unique wp:docPr.id [1,2,3,5,4,6], valid image rels,
   Fig 3 wp:extent/a:ext unchanged, Fig 6 wp:extent == a:ext == 5184000x1728000,
   unique w14:paraId, P32 section break intact, headers/footers intact, updateFields=true.
4. Headings & TOC: 8 Heading 1 + 25 Heading 2 = 33 headings, TOC cache contains 33 entries
   (including Chapter 8 and 3 subsections), 33 PAGEREFs, 0 bookmark errors.
5. Captions & Tables: 6 fig captions + 11 table captions = 17 Captions, body references Fig 6 & Table 11,
   11 tables / 72 rows / 263 cells, Table 11 gridCols & cell widths == [1450, 1950, 2556, 2350] dxa.
"""
import hashlib
import io
import json
import math
import os
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
from docx import Document
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v5_kit import ALLOWED_PALETTE, BOLD_FONT_PATH, REG_FONT_PATH, STYLES

DELIV_DOCX = sys.argv[1] if len(sys.argv) > 1 else r"q:\workspace\2026Spring2Winter\ThatsNOTMyBusiness\国电南自项目-技术平台\交付物\多租户平台架构设计方案.docx"
SCRATCH = r"C:\Users\48520\.gemini\antigravity\brain\a30d4219-a74d-4aa3-acdc-9cc361b82c18\scratch\r33"
FIG4_PNG = os.path.join(SCRATCH, "fig4_v5_r33.png")
FIG4_JSON = os.path.join(SCRATCH, "fig4_v5_r33.json")
FIG6_PNG = os.path.join(SCRATCH, "fig6_v5_final.png")
FIG6_JSON = os.path.join(SCRATCH, "fig6_v5_final.json")

BASELINE_MD5 = {
    "word/media/image1.png": "1c1bf9204e267fb43dec884c34faa1c2",
    "word/media/image2.png": "dc51ca14cc92cb7033d032ec62dc533d",
    "word/media/image3.png": "be68d0acc6b7f4c248c04bc1696a0fef",
    "word/media/image5.png": "67ab2e199f9de0fc6084c8015f19deff",
}

_fc = {}


def get_font(bold, size):
    key = (bold, size)
    if key not in _fc:
        _fc[key] = ImageFont.truetype(BOLD_FONT_PATH if bold else REG_FONT_PATH, size)
    return _fc[key]


def ink_h_font(bold, size):
    bb = get_font(bold, size).getbbox("国")
    return bb[3] - bb[1]


def measure_text_ink_h(text, bold, size):
    f = get_font(bold, size)
    pad = 16
    w = max(120, int(f.getlength(text)) + pad * 2)
    h = int(size * 2.2) + pad * 2
    im = Image.new("RGB", (w, h), "#FFFFFF")
    d = ImageDraw.Draw(im)
    d.text((pad, pad), text, font=f, fill="#000000")
    arr = np.asarray(im, dtype=np.int16)
    ink = (arr < 128).any(axis=2)
    rows = np.where(ink.any(axis=1))[0]
    return int(rows[-1] - rows[0] + 1) if len(rows) else 0


def count_dark_blocks(png_bytes):
    a = np.asarray(Image.open(io.BytesIO(png_bytes)).convert("RGB"))
    H, W = a.shape[:2]
    L = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    dark = (L < 100).astype(np.int64)
    S = 24
    ii = np.zeros((H + 1, W + 1), dtype=np.int64)
    ii[1:, 1:] = dark.cumsum(0).cumsum(1)
    win = ii[S:, S:] - ii[:-S, S:] - ii[S:, :-S] + ii[:-S, :-S]
    return int((win[84 - S + 1:, :] == S * S).sum())


def check_v5_fig(label, png_bytes, json_path, exp_w, exp_h):
    im = Image.open(io.BytesIO(png_bytes))
    W, H = im.size
    dpi = im.info.get("dpi", (0, 0))
    dpi_ok = abs(dpi[0] - 300) < 0.5 and abs(dpi[1] - 300) < 0.5
    data = json.load(open(json_path, encoding="utf-8"))
    if not data.get("boxes") or not data.get("texts"):
        print(f"V5_{label}: FAIL | empty boxes/texts in {json_path}")
        return False

    a1 = (W == exp_w and H == exp_h and dpi_ok)
    sizes = sorted({t["size"] for t in data["texts"]})
    ink_fails = []
    for t in data["texts"]:
        if re.search(r"[\u4e00-\u9fff]", t["text"]):
            ih = measure_text_ink_h(t["text"], t["bold"], t["size"])
            req = 38 if t["size"] == 40 else (32 if t["size"] == 38 else (27 if t["size"] == 30 else 25))
            if ih < req:
                ink_fails.append((t["id"], t["text"], t["size"], ih, req))
    a2 = set(sizes).issubset({40, 38, 30, 28}) and not ink_fails
    dark_blocks = count_dark_blocks(png_bytes)
    a3 = (dark_blocks == 0)
    bad_colors = set(data["colors_used"]) - ALLOWED_PALETTE
    a4 = (len(bad_colors) == 0)

    boxes, texts, lines = data["boxes"], data["texts"], data["lines"]

    def rect(t):
        h = ink_h_font(t["bold"], t["size"])
        return (t["x"], t["y"], t["x"] + h, t["y"] + t["w"]) if t.get("vertical") else (t["x"], t["y"], t["x"] + t["w"], t["y"] + h)

    def inter(a, b, pad=0):
        return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])

    a5_fails = []
    min_m = 999
    for b in boxes:
        if b["x1"] < 0 or b["y1"] < 0 or b["x2"] > W or b["y2"] > H:
            a5_fails.append(f"box_oob:{b['id']}")
    for t in texts:
        if t.get("free"):
            continue
        r = rect(t)
        ax, ay = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
        cands = [b for b in boxes if b["x1"] <= ax <= b["x2"] and b["y1"] <= ay <= b["y2"]]
        if not cands:
            a5_fails.append(f"no_box:{t['id']}")
            continue
        c = min(cands, key=lambda b: (b["x2"] - b["x1"]) * (b["y2"] - b["y1"]))
        m = min(r[0] - c["x1"], c["x2"] - r[2], r[1] - c["y1"], c["y2"] - r[3])
        if not t.get("vertical"):
            min_m = min(min_m, m)
        if m < 6:
            a5_fails.append(f"margin:{t['id']}={m:.0f}px")
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            if inter(rect(texts[i]), rect(texts[j]), -3):
                a5_fails.append(f"overlap:{texts[i]['id']}x{texts[j]['id']}")
    for ln in lines:
        if ln["id"].startswith("leg"):
            continue
        pts = ln.get("pts") or [[ln["x1"], ln["y1"]], [ln["x2"], ln["y2"]]]
        for (qx1, qy1), (qx2, qy2) in zip(pts[:-1], pts[1:]):
            n = max(int(math.hypot(qx2 - qx1, qy2 - qy1)), 2)
            for s in range(n + 1):
                f = s / float(n)
                px, py = qx1 + (qx2 - qx1) * f, qy1 + (qy2 - qy1) * f
                for t in texts:
                    if inter((px, py, px, py), rect(t), 2):
                        a5_fails.append(f"arrow_hit:{ln['id']}->{t['id']}")
                        break
    a5 = not a5_fails
    stroke_bad = [b["id"] for b in boxes if b["width"] not in (0, 2)]
    arrow_bad = [ln["id"] for ln in lines if ln["style"] not in STYLES]
    a6 = (not stroke_bad and not arrow_bad)
    ok = all([a1, a2, a3, a4, a5, a6])
    print(f"V5_{label}: {'PASS' if ok else 'FAIL'} | {W}x{H} dpi={dpi[0]:.1f} sizes={sizes} dark={dark_blocks} bad_col={sorted(bad_colors)} min_margin={min_m:.0f}px a5_fails={a5_fails} ink_fails={ink_fails}")
    return ok


def main():
    failures = []

    def check(cond, msg):
        status = "PASS" if cond else "FAIL"
        print(f"  [{status}] {msg}")
        if not cond:
            failures.append(msg)

    print(f"=== VERIFY_R33_DOCX: {DELIV_DOCX} ===")
    assert os.path.exists(DELIV_DOCX), f"Missing docx: {DELIV_DOCX}"

    with zipfile.ZipFile(DELIV_DOCX, "r") as z:
        # 1. Media MD5 checks
        for path, exp_md5 in BASELINE_MD5.items():
            act = hashlib.md5(z.read(path)).hexdigest()
            check(act == exp_md5, f"{path} MD5 unchanged ({act[:12]})")

        fig4_disk = open(FIG4_PNG, "rb").read()
        fig6_disk = open(FIG6_PNG, "rb").read()
        img4_emb = z.read("word/media/image4.png")
        img6_emb = z.read("word/media/image6.png")
        check(hashlib.md5(img4_emb).hexdigest() == hashlib.md5(fig4_disk).hexdigest(), "image4.png matches fig4_v5_r33.png")
        check(hashlib.md5(img6_emb).hexdigest() == hashlib.md5(fig6_disk).hexdigest(), "image6.png matches fig6_v5_final.png")

        # 2. v5 visual & layout checks on embedded Fig 4 & Fig 6
        check(check_v5_fig("FIG4", img4_emb, FIG4_JSON, 2400, 1579), "Fig 4 embedded passes v5 A1-A6")
        check(check_v5_fig("FIG6", img6_emb, FIG6_JSON, 2400, 800), "Fig 6 embedded passes v5 A1-A6")

        # 3. settings.xml updateFields (must be true) & rels integrity
        sxml = z.read("word/settings.xml")
        s_root = ET.fromstring(sxml)
        W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        uf_els = [el for el in s_root.iter(f"{W_NS}updateFields")]
        check(
            len(uf_els) >= 1 and uf_els[0].get(f"{W_NS}val", "").lower() in ("true", "1", "on"),
            f"settings.xml keeps w:updateFields='true' (got {[el.attrib for el in uf_els]})",
        )

        rels_root = ET.fromstring(z.read("word/_rels/document.xml.rels"))
        rel_map = {el.get("Id"): el.get("Target") for el in rels_root}
        z_names = set(z.namelist())
        img_rels = {el.get("Id"): el.get("Target") for el in rels_root if el.get("Type", "").endswith("/image")}
        check(len(img_rels) == 6, f"6 image relationships (got {len(img_rels)}: {sorted(img_rels.items())})")
        for rid, tgt in img_rels.items():
            full = "word/" + tgt.lstrip("/")
            check(full in z_names, f"rel {rid} -> {full} exists")
        check("header1.xml" in rel_map.values() and "footer1.xml" in rel_map.values(), "header1.xml & footer1.xml rels intact")

        # 4. XML drawings, docPr, extents, paraId uniqueness, bookmarks & TOC errors
        dxml = z.read("word/document.xml")
        check("错误！未定义书签".encode("utf-8") not in dxml, "Zero '错误！未定义书签' errors")
        pageref_targets = [m.decode("ascii") for m in re.findall(rb"PAGEREF\s+(_Toc\d+)", dxml)]
        check(len(pageref_targets) == 33, f"TOC has 33 PAGEREF fields (got {len(pageref_targets)})")

        root = ET.fromstring(dxml)
        WP_NS = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
        A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
        W14_NS = "{http://schemas.microsoft.com/office/word/2010/wordml}"

        bookmarks = {el.get(f"{W_NS}name") for el in root.iter(f"{W_NS}bookmarkStart") if el.get(f"{W_NS}name")}
        missing_bms = [t for t in pageref_targets if t not in bookmarks]
        check(not missing_bms, f"All 33 PAGEREF bookmarks exist (missing={missing_bms})")

        inlines = list(root.iter(f"{WP_NS}inline"))
        check(len(inlines) == 6, f"6 wp:inline drawings (got {len(inlines)})")

        docpr_ids = [el.get("id") for el in root.iter(f"{WP_NS}docPr")]
        check(docpr_ids == ["1", "2", "3", "5", "4", "6"], f"wp:docPr.id matches exact [1,2,3,5,4,6] (got {docpr_ids})")

        # Check Fig 3 (id=3) & Fig 6 (id=6) extents AND actual blip targets
        expected_media_by_id = {
            "1": "media/image1.png",
            "2": "media/image2.png",
            "3": "media/image3.png",
            "5": "media/image4.png",
            "4": "media/image5.png",
            "6": "media/image6.png",
        }
        for inl in inlines:
            dp = inl.find(f"{WP_NS}docPr")
            ext = inl.find(f"{WP_NS}extent")
            aext = inl.find(f".//{A_NS}xfrm/{A_NS}ext")
            blip = inl.find(f".//{A_NS}blip")
            did = dp.get("id")
            embed_rid = blip.get(f"{R_NS}embed") if blip is not None else None
            actual_tgt = rel_map.get(embed_rid)
            check(actual_tgt == expected_media_by_id.get(did), f"docPr id={did} maps via {embed_rid} -> {actual_tgt}")
            if did == "3":
                check(ext.get("cx") == "4701396" and ext.get("cy") == "4078461", f"Fig 3 wp:extent preserved ({ext.get('cx')}x{ext.get('cy')})")
                check(aext.get("cx") == "4712662" and aext.get("cy") == "4088234", f"Fig 3 a:ext preserved ({aext.get('cx')}x{aext.get('cy')})")
            if did == "6":
                check(ext.get("cx") == "5184000" and ext.get("cy") == "1728000", f"Fig 6 wp:extent == 5184000x1728000")
                check(aext.get("cx") == "5184000" and aext.get("cy") == "1728000", f"Fig 6 a:ext == 5184000x1728000")

        para_ids = [el.get(f"{W14_NS}paraId") for el in root.iter(f"{W_NS}p") if el.get(f"{W14_NS}paraId")]
        check(len(para_ids) == len(set(para_ids)), f"All {len(para_ids)} w14:paraId values are unique")

        sectprs = list(root.iter(f"{W_NS}sectPr"))
        check(len(sectprs) == 2, f"2 section properties preserved (got {len(sectprs)})")

    # 5. python-docx headings, TOC entries, captions, tables
    doc = Document(DELIV_DOCX)
    h1 = [p.text for p in doc.paragraphs if p.style and p.style.name == "Heading 1"]
    h2 = [p.text for p in doc.paragraphs if p.style and p.style.name == "Heading 2"]
    toc1 = [p.text for p in doc.paragraphs if p.style and p.style.name == "toc 1"]
    toc2 = [p.text for p in doc.paragraphs if p.style and p.style.name == "toc 2"]
    check(len(h1) == 8 and len(h2) == 25, f"Headings: H1={len(h1)}, H2={len(h2)} (expect 8, 25)")
    check(len(toc1) == 8 and len(toc2) == 25, f"TOC cache: toc1={len(toc1)}, toc2={len(toc2)} (expect 8, 25)")
    check(any("八、平台建设与演进路径" in t for t in toc1), "TOC includes Chapter 8 title")
    check(any("试点验证与上线建议" in t for t in toc2), "TOC includes Ch 8(3) title")

    caps = [p.text for p in doc.paragraphs if p.style and p.style.name == "Caption"]
    fig_caps = [c for c in caps if c.startswith("图 ")]
    tbl_caps = [c for c in caps if c.startswith("表 ")]
    check(len(fig_caps) == 6 and len(tbl_caps) == 11 and len(caps) == 17, f"Captions: figs={len(fig_caps)}, tbls={len(tbl_caps)}, total={len(caps)}")
    check(any(c == "图 6　多租户平台分期建设与演进路径示意图" for c in fig_caps), "Fig 6 caption exact match")

    # Verify body references Fig 6 & Table 11
    body_non_cap = "\n".join(p.text for p in doc.paragraphs if p.style and p.style.name not in ("Caption", "toc 1", "toc 2"))
    check("图 6" in body_non_cap and "表 11" in body_non_cap, "Body references both 图 6 and 表 11")
    check("具体要求见第八章（三）" not in body_non_cap, "Old dangling Ch5->Ch8(3) wording removed")

    # Verify tables
    n_tbl = len(doc.tables)
    n_rows = sum(len(t.rows) for t in doc.tables)
    n_cells = sum(len(r.cells) for t in doc.tables for r in t.rows)
    check(n_tbl == 11 and n_rows == 72 and n_cells == 263, f"Tables: {n_tbl}, rows: {n_rows}, cells: {n_cells} (expect 11/72/263)")

    t11_xml = doc.tables[10]._tbl
    grid_ws = [el.get(qn("w:w")) for el in t11_xml.find(qn("w:tblGrid"))]
    check(grid_ws == ["1450", "1950", "2556", "2350"], f"Table 11 gridCols preserved: {grid_ws}")
    for ri, tr in enumerate(t11_xml.findall(qn("w:tr"))):
        rws = [tc.find(qn("w:tcPr")).find(qn("w:tcW")).get(qn("w:w")) for tc in tr.findall(qn("w:tc"))]
        check(rws == ["1450", "1950", "2556", "2350"], f"Table 11 row{ri} tcW preserved: {rws}")

    # Verify Fig 6 image paragraph keep_with_next
    fig6_ps = [i for i, p in enumerate(doc.paragraphs) if p.text == "图 6　多租户平台分期建设与演进路径示意图"]
    check(len(fig6_ps) == 1, "Unique Fig 6 caption paragraph")
    if fig6_ps:
        img_p = doc.paragraphs[fig6_ps[0] - 1]
        check(img_p.paragraph_format.keep_with_next is True, "Fig 6 image paragraph keep_with_next=True")

    print(f"\nVERIFY_R33_DOCX OVERALL: {'ALL_PASS' if not failures else f'FAIL ({len(failures)})'}")
    for f in failures:
        print("  FAIL:", f)
    sys.exit(0 if not failures else 1)


if __name__ == "__main__":
    main()
