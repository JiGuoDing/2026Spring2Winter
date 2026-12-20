# -*- coding: utf-8 -*-
"""Safely replace image1..image5 in 多租户平台架构设计方案.docx with v5 final PNGs and exact extents.

Guarantees:
- Checks no '~$' Word lock files exist.
- Computes SHA256 fingerprint of all paragraph texts & table texts BEFORE and AFTER — must match 100% identically.
- Leaves prose, captions, tables, page breaks, TOC, updateFields, and 交付物/archive/ untouched.
"""
import hashlib
import io
import os
import sys
import zipfile
from xml.etree import ElementTree as ET
from PIL import Image
from docx import Document
from docx.oxml.ns import qn

DELIV_DIR = r"q:\workspace\2026Spring2Winter\ThatsNOTMyBusiness\国电南自项目-技术平台\交付物"
DOCX_PATH = os.path.join(DELIV_DIR, "多租户平台架构设计方案.docx")
BACKUP_PATH = os.path.join(DELIV_DIR, "多租户平台架构设计方案 - 1220-v5五图改版前副本.docx")
ART_DIR = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9"
TMP_DOCX = os.path.join(ART_DIR, "scratch", "tmp_v5.docx")
STRIP_OUT = os.path.join(ART_DIR, "scratch", "five_figs_strip_v5.png")

TARGETS = [
    (1, "总体架构", "word/media/image1.png", 2400, 1434, 5184000, 3097440, "14.4 × 8.60 cm"),
    (2, "九个功能模块", "word/media/image2.png", 2400, 1066, 5184000, 2302560, "14.4 × 6.40 cm"),
    (3, "泳道", "word/media/image3.png", 2400, 2082, 5184000, 4497120, "14.4 × 12.49 cm"),
    (4, "端到端", "word/media/image4.png", 2400, 1579, 5184000, 3410640, "14.4 × 9.47 cm"),
    (5, "隔离方案总览", "word/media/image5.png", 2400, 1069, 5184000, 2309040, "14.4 × 6.41 cm"),
]


def md5_8(b):
    return hashlib.md5(b).hexdigest()[:8]


def text_fingerprint(doc_path):
    d = Document(doc_path)
    p_txt = "\n".join(p.text for p in d.paragraphs)
    t_txt = "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
    h = hashlib.sha256((p_txt + "\n||TBL||\n" + t_txt).encode("utf-8")).hexdigest()
    return len(d.paragraphs), len(d.tables), h


def main():
    locks = [f for f in os.listdir(DELIV_DIR) if f.startswith("~$")]
    assert not locks, f"Word lock files found: {locks}"
    assert os.path.exists(BACKUP_PATH), f"Backup missing: {BACKUP_PATH}"

    n_p0, n_t0, fp0 = text_fingerprint(DOCX_PATH)
    print(f"BEFORE: paras={n_p0}, tables={n_t0}, sha256={fp0[:16]}, bytes={os.path.getsize(DOCX_PATH)}")

    # Update extents only in document.xml via python-docx
    doc = Document(DOCX_PATH)
    img_ps = {}
    for no, kw, media_path, pw, ph, cx, cy, cm_lbl in TARGETS:
        ch = [i for i, p in enumerate(doc.paragraphs) if p.text.strip().startswith(f"图 {no}") and kw in p.text]
        assert len(ch) == 1, f"Expected 1 caption for Fig {no}, got {ch}"
        ip = doc.paragraphs[ch[0] - 1]._p
        img_ps[no] = ip
        for el in ip.findall(".//" + qn("wp:extent")):
            old_cx, old_cy = el.get("cx"), el.get("cy")
            el.set("cx", str(cx))
            el.set("cy", str(cy))
            print(f"  Fig{no} wp:extent {old_cx}x{old_cy} -> {cx}x{cy} ({cm_lbl})")
        for el in ip.findall(".//" + qn("a:ext")):
            if el.get("cx") and el.get("cy"):
                old_cx, old_cy = el.get("cx"), el.get("cy")
                el.set("cx", str(cx))
                el.set("cy", str(cy))
                print(f"  Fig{no} a:ext     {old_cx}x{old_cy} -> {cx}x{cy} ({cm_lbl})")

    os.makedirs(os.path.dirname(TMP_DOCX), exist_ok=True)
    doc.save(TMP_DOCX)

    # Replace image1..image5 raw PNG bytes inside zip
    new_blobs = {}
    for no, _, media_path, pw, ph, _, _, _ in TARGETS:
        p = os.path.join(ART_DIR, f"fig{no}_v5_final.png")
        with open(p, "rb") as f:
            b = f.read()
        with Image.open(io.BytesIO(b)) as im:
            assert im.size == (pw, ph), f"Fig {no} size mismatch: {im.size}"
        new_blobs[media_path] = (no, b)

    with zipfile.ZipFile(TMP_DOCX, "r") as zin:
        root = ET.fromstring(zin.read("word/_rels/document.xml.rels"))
        r_map = {el.get("Id"): el.get("Target") for el in root}
        for no, _, exp_media, *_ in TARGETS:
            blips = img_ps[no].findall(".//" + qn("a:blip"))
            assert len(blips) == 1
            actual_media = "word/" + r_map[blips[0].get(qn("r:embed"))].lstrip("/")
            assert actual_media == exp_media, f"Fig {no} media mismatch: {actual_media} != {exp_media}"

        with zipfile.ZipFile(DOCX_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename in new_blobs:
                    no, data = new_blobs[item.filename]
                    zout.writestr(item, data)
                    print(f"REPLACED {item.filename} (Fig{no}): md5={md5_8(data)}, bytes={len(data)}")
                else:
                    zout.writestr(item, zin.read(item.filename))

    # Post-check integrity
    n_p1, n_t1, fp1 = text_fingerprint(DOCX_PATH)
    print(f"AFTER:  paras={n_p1}, tables={n_t1}, sha256={fp1[:16]}, bytes={os.path.getsize(DOCX_PATH)}")
    assert n_p0 == n_p1 and n_t0 == n_t1 and fp0 == fp1, "TEXT FINGERPRINT CHANGED! ABORTING!"
    print("TEXT_LOSSLESS_CHECK: PASS (100% identical SHA256)")

    # Verify extracted media MD5 & build 5-fig strip
    imgs = []
    with zipfile.ZipFile(DOCX_PATH, "r") as z:
        for no, _, media_path, pw, ph, _, _, _ in TARGETS:
            raw = z.read(media_path)
            exp_md5 = md5_8(new_blobs[media_path][1])
            act_md5 = md5_8(raw)
            assert act_md5 == exp_md5, f"Extracted MD5 mismatch on {media_path}"
            im = Image.open(io.BytesIO(raw))
            dpi = im.info.get("dpi")
            print(f"  VERIFY {media_path}: md5={act_md5}, size={im.size}, dpi={dpi}")
            imgs.append(im.convert("RGB"))

    tw = 1200
    gap = 28
    resized = [im.resize((tw, round(im.height * tw / im.width)), Image.Resampling.LANCZOS) for im in imgs]
    total_h = sum(im.height for im in resized) + gap * (len(resized) + 1)
    canvas = Image.new("RGB", (tw + 40, total_h), "#E2E8F0")
    y = gap
    for im in resized:
        canvas.paste(im, (20, y))
        y += im.height + gap
    canvas.save(STRIP_OUT, format="PNG")
    print(f"STITCHED: {STRIP_OUT} ({canvas.size[0]}x{canvas.size[1]})")
    print("APPLY_V5_DOCX: ALL_PASS")


if __name__ == "__main__":
    main()
