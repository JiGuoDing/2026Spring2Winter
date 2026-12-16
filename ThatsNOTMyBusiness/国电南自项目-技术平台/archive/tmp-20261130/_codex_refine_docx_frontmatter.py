from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_NS = "http://www.w3.org/XML/1998/namespace"
W = f"{{{W_NS}}}"

PPR_ORDER = {
    "pStyle": 0,
    "keepNext": 1,
    "keepLines": 2,
    "pageBreakBefore": 3,
    "framePr": 4,
    "widowControl": 5,
    "numPr": 6,
    "suppressLineNumbers": 7,
    "pBdr": 8,
    "shd": 9,
    "tabs": 10,
    "suppressAutoHyphens": 11,
    "kinsoku": 12,
    "wordWrap": 13,
    "overflowPunct": 14,
    "topLinePunct": 15,
    "autoSpaceDE": 16,
    "autoSpaceDN": 17,
    "bidi": 18,
    "adjustRightInd": 19,
    "snapToGrid": 20,
    "spacing": 21,
    "ind": 22,
    "contextualSpacing": 23,
    "mirrorIndents": 24,
    "suppressOverlap": 25,
    "jc": 26,
    "textDirection": 27,
    "textAlignment": 28,
    "textboxTightWrap": 29,
    "outlineLvl": 30,
    "divId": 31,
    "cnfStyle": 32,
    "rPr": 33,
    "sectPr": 34,
    "pPrChange": 35,
}


def qn(local: str) -> str:
    return W + local


def local_name(element: etree._Element) -> str:
    return etree.QName(element).localname


def parse_xml(data: bytes) -> etree._Element:
    parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, huge_tree=True)
    return etree.fromstring(data, parser=parser)


def serialize_xml(root: etree._Element) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def ensure_child(parent: etree._Element, tag: str) -> etree._Element:
    child = parent.find(tag)
    if child is not None:
        return child
    return etree.SubElement(parent, tag)


def set_rfonts(rpr: etree._Element) -> None:
    fonts = ensure_child(rpr, qn("rFonts"))
    for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme", "hint"):
        fonts.attrib.pop(qn(attr), None)
    fonts.set(qn("ascii"), "Arial")
    fonts.set(qn("hAnsi"), "Arial")
    fonts.set(qn("eastAsia"), "黑体")
    fonts.set(qn("cs"), "Arial")


def set_size(rpr: etree._Element, half_points: int) -> None:
    for name in ("sz", "szCs"):
        node = ensure_child(rpr, qn(name))
        node.set(qn("val"), str(half_points))


def set_color(rpr: etree._Element, color: str) -> None:
    node = ensure_child(rpr, qn("color"))
    for attr in ("themeColor", "themeTint", "themeShade"):
        node.attrib.pop(qn(attr), None)
    node.set(qn("val"), color)


def set_spacing(ppr: etree._Element, *, before: int, after: int, line: int = 280) -> None:
    spacing = ensure_child(ppr, qn("spacing"))
    spacing.set(qn("before"), str(before))
    spacing.set(qn("after"), str(after))
    spacing.set(qn("line"), str(line))
    spacing.set(qn("lineRule"), "auto")


def sort_ppr(ppr: etree._Element) -> None:
    children = list(ppr)
    children.sort(key=lambda child: PPR_ORDER.get(local_name(child), 1000))
    for child in children:
        ppr.remove(child)
    ppr.extend(children)


def ensure_ppr(paragraph: etree._Element) -> etree._Element:
    ppr = paragraph.find(qn("pPr"))
    if ppr is not None:
        return ppr
    ppr = etree.Element(qn("pPr"))
    paragraph.insert(0, ppr)
    return ppr


def ensure_rpr(run: etree._Element) -> etree._Element:
    rpr = run.find(qn("rPr"))
    if rpr is not None:
        return rpr
    rpr = etree.Element(qn("rPr"))
    run.insert(0, rpr)
    return rpr


def style_map(styles_root: etree._Element) -> dict[str, etree._Element]:
    result: dict[str, etree._Element] = {}
    for style in styles_root.findall(qn("style")):
        name_node = style.find(qn("name"))
        if name_node is not None:
            result[name_node.get(qn("val"), "").casefold()] = style
    return result


def add_paragraph_style(
    styles_root: etree._Element,
    *,
    style_id: str,
    name: str,
    based_on: str,
    next_style: str,
) -> etree._Element:
    style = etree.SubElement(styles_root, qn("style"))
    style.set(qn("type"), "paragraph")
    style.set(qn("styleId"), style_id)
    etree.SubElement(style, qn("name")).set(qn("val"), name)
    etree.SubElement(style, qn("basedOn")).set(qn("val"), based_on)
    etree.SubElement(style, qn("next")).set(qn("val"), next_style)
    etree.SubElement(style, qn("qFormat"))
    return style


def add_character_style(
    styles_root: etree._Element,
    *,
    style_id: str,
    name: str,
    based_on: str,
) -> etree._Element:
    style = etree.SubElement(styles_root, qn("style"))
    style.set(qn("type"), "character")
    style.set(qn("styleId"), style_id)
    etree.SubElement(style, qn("name")).set(qn("val"), name)
    etree.SubElement(style, qn("basedOn")).set(qn("val"), based_on)
    etree.SubElement(style, qn("qFormat"))
    return style


def update_caption_styles(styles_root: etree._Element) -> dict[str, str]:
    styles = style_map(styles_root)
    normal_id = styles["normal"].get(qn("styleId"))
    default_font_id = styles["default paragraph font"].get(qn("styleId"))
    caption_id = styles["caption"].get(qn("styleId"))

    caption_label_id = "CaptionLabel"
    if "caption label" not in styles:
        label_style = add_character_style(
            styles_root,
            style_id=caption_label_id,
            name="Caption Label",
            based_on=default_font_id,
        )
        label_rpr = etree.SubElement(label_style, qn("rPr"))
        etree.SubElement(label_rpr, qn("b"))
        etree.SubElement(label_rpr, qn("bCs"))
        styles["caption label"] = label_style
    else:
        caption_label_id = styles["caption label"].get(qn("styleId"))

    figure_id = "FigureCaption"
    if "figure caption" not in styles:
        figure_style = add_paragraph_style(
            styles_root,
            style_id=figure_id,
            name="Figure Caption",
            based_on=caption_id,
            next_style=normal_id,
        )
        figure_ppr = etree.SubElement(figure_style, qn("pPr"))
        set_spacing(figure_ppr, before=100, after=180, line=280)
        alignment = etree.SubElement(figure_ppr, qn("jc"))
        alignment.set(qn("val"), "center")
        keep_next = etree.SubElement(figure_ppr, qn("keepNext"))
        keep_next.set(qn("val"), "0")
        figure_rpr = etree.SubElement(figure_style, qn("rPr"))
        set_rfonts(figure_rpr)
        set_color(figure_rpr, "334155")
        set_size(figure_rpr, 20)
        sort_ppr(figure_ppr)
        styles["figure caption"] = figure_style
    else:
        figure_id = styles["figure caption"].get(qn("styleId"))

    table_id = "TableCaption"
    if "table caption" not in styles:
        table_style = add_paragraph_style(
            styles_root,
            style_id=table_id,
            name="Table Caption",
            based_on=caption_id,
            next_style=normal_id,
        )
        table_ppr = etree.SubElement(table_style, qn("pPr"))
        set_spacing(table_ppr, before=120, after=60, line=280)
        alignment = etree.SubElement(table_ppr, qn("jc"))
        alignment.set(qn("val"), "center")
        etree.SubElement(table_ppr, qn("keepNext"))
        table_rpr = etree.SubElement(table_style, qn("rPr"))
        set_rfonts(table_rpr)
        set_color(table_rpr, "334155")
        set_size(table_rpr, 20)
        sort_ppr(table_ppr)
        styles["table caption"] = table_style
    else:
        table_id = styles["table caption"].get(qn("styleId"))

    return {
        "caption_label": caption_label_id,
        "figure_caption": figure_id,
        "table_caption": table_id,
    }


def update_header_footer_styles(styles_root: etree._Element) -> tuple[str, str]:
    styles = style_map(styles_root)
    header_id = styles["header"].get(qn("styleId"))
    footer_id = styles["footer"].get(qn("styleId"))
    for style_name in ("header", "footer"):
        style = styles[style_name]
        ppr = ensure_child(style, qn("pPr"))
        set_spacing(ppr, before=0, after=0, line=240)
        jc = ensure_child(ppr, qn("jc"))
        jc.set(qn("val"), "left")
        sort_ppr(ppr)
        rpr = ensure_child(style, qn("rPr"))
        set_rfonts(rpr)
        set_color(rpr, "000000")
        set_size(rpr, 17)
    return header_id, footer_id


def set_style_id(paragraph: etree._Element, style_id: str) -> None:
    ppr = ensure_ppr(paragraph)
    pstyle = ensure_child(ppr, qn("pStyle"))
    pstyle.set(qn("val"), style_id)


def add_tabs(ppr: etree._Element, right_tab: int = 9638) -> None:
    for child in list(ppr.findall(qn("tabs"))):
        ppr.remove(child)
    tabs = etree.Element(qn("tabs"))
    tab = etree.SubElement(tabs, qn("tab"))
    tab.set(qn("val"), "right")
    tab.set(qn("pos"), str(right_tab))
    first_non_style = 0
    if ppr.find(qn("pStyle")) is not None:
        first_non_style = list(ppr).index(ppr.find(qn("pStyle"))) + 1
    ppr.insert(first_non_style, tabs)


def add_text_run(paragraph: etree._Element, text: str, *, bold: bool = False) -> etree._Element:
    run = etree.SubElement(paragraph, qn("r"))
    rpr = etree.SubElement(run, qn("rPr"))
    if bold:
        etree.SubElement(rpr, qn("b"))
        etree.SubElement(rpr, qn("bCs"))
    text_node = etree.SubElement(run, qn("t"))
    text_node.set(f"{{{XML_NS}}}space", "preserve")
    text_node.text = text
    return run


def add_tab_run(paragraph: etree._Element) -> None:
    run = etree.SubElement(paragraph, qn("r"))
    etree.SubElement(run, qn("tab"))


def add_field(
    paragraph: etree._Element,
    instruction: str,
    cached_result: str,
    *,
    bold: bool = False,
) -> None:
    begin_run = etree.SubElement(paragraph, qn("r"))
    begin_rpr = etree.SubElement(begin_run, qn("rPr"))
    if bold:
        etree.SubElement(begin_rpr, qn("b"))
        etree.SubElement(begin_rpr, qn("bCs"))
    begin = etree.SubElement(begin_run, qn("fldChar"))
    begin.set(qn("fldCharType"), "begin")
    begin.set(qn("dirty"), "true")

    instr_run = etree.SubElement(paragraph, qn("r"))
    instr_rpr = etree.SubElement(instr_run, qn("rPr"))
    if bold:
        etree.SubElement(instr_rpr, qn("b"))
        etree.SubElement(instr_rpr, qn("bCs"))
    instr = etree.SubElement(instr_run, qn("instrText"))
    instr.set(f"{{{XML_NS}}}space", "preserve")
    instr.text = f" {instruction} "

    separate_run = etree.SubElement(paragraph, qn("r"))
    separate_rpr = etree.SubElement(separate_run, qn("rPr"))
    if bold:
        etree.SubElement(separate_rpr, qn("b"))
        etree.SubElement(separate_rpr, qn("bCs"))
    separate = etree.SubElement(separate_run, qn("fldChar"))
    separate.set(qn("fldCharType"), "separate")

    add_text_run(paragraph, cached_result, bold=bold)

    end_run = etree.SubElement(paragraph, qn("r"))
    end_rpr = etree.SubElement(end_run, qn("rPr"))
    if bold:
        etree.SubElement(end_rpr, qn("b"))
        etree.SubElement(end_rpr, qn("bCs"))
    end = etree.SubElement(end_run, qn("fldChar"))
    end.set(qn("fldCharType"), "end")


def rebuild_header(header_root: etree._Element, header_style_id: str) -> None:
    for child in list(header_root):
        header_root.remove(child)
    paragraph = etree.SubElement(header_root, qn("p"))
    ppr = etree.SubElement(paragraph, qn("pPr"))
    etree.SubElement(ppr, qn("pStyle")).set(qn("val"), header_style_id)
    set_spacing(ppr, before=0, after=40, line=240)
    add_tabs(ppr)
    border = etree.SubElement(ppr, qn("pBdr"))
    bottom = etree.SubElement(border, qn("bottom"))
    bottom.set(qn("val"), "single")
    bottom.set(qn("sz"), "4")
    bottom.set(qn("space"), "3")
    bottom.set(qn("color"), "D7DEE8")
    etree.SubElement(ppr, qn("jc")).set(qn("val"), "left")
    sort_ppr(ppr)
    add_text_run(paragraph, "集团级多租户技术平台架构设计方案")
    add_tab_run(paragraph)
    add_text_run(paragraph, "修订定稿", bold=True)


def rebuild_footer(footer_root: etree._Element, footer_style_id: str) -> None:
    for child in list(footer_root):
        footer_root.remove(child)
    paragraph = etree.SubElement(footer_root, qn("p"))
    ppr = etree.SubElement(paragraph, qn("pPr"))
    etree.SubElement(ppr, qn("pStyle")).set(qn("val"), footer_style_id)
    set_spacing(ppr, before=0, after=0, line=240)
    add_tabs(ppr)
    etree.SubElement(ppr, qn("jc")).set(qn("val"), "left")
    sort_ppr(ppr)
    add_text_run(paragraph, "国电南自技术平台组")
    add_tab_run(paragraph)
    add_text_run(paragraph, "第 ")
    add_field(paragraph, "PAGE", "1", bold=True)
    add_text_run(paragraph, " 页 / 共 ")
    add_field(paragraph, "NUMPAGES", "11", bold=True)
    add_text_run(paragraph, " 页")


def clean_paragraph_ppr(ppr: etree._Element) -> None:
    for child in list(ppr):
        if local_name(child) not in {"pStyle", "rPr"}:
            ppr.remove(child)


def add_caption_runs(
    paragraph: etree._Element,
    label: str,
    title: str,
    *,
    caption_label_id: str,
) -> None:
    label_run = etree.SubElement(paragraph, qn("r"))
    label_rpr = etree.SubElement(label_run, qn("rPr"))
    etree.SubElement(label_rpr, qn("rStyle")).set(qn("val"), caption_label_id)
    label_text = etree.SubElement(label_run, qn("t"))
    label_text.text = label

    title_run = etree.SubElement(paragraph, qn("r"))
    title_text = etree.SubElement(title_run, qn("t"))
    title_text.set(f"{{{XML_NS}}}space", "preserve")
    title_text.text = "\u3000" + title


def update_captions(
    document_root: etree._Element,
    *,
    style_ids: dict[str, str],
) -> dict[str, object]:
    counts: Counter[str] = Counter()
    caption_pattern = re.compile(r"^([图表]\s*\d+)\s*(?:[｜|]|\u3000)?\s*(.+)$")
    previous_paragraph: etree._Element | None = None
    for paragraph in document_root.iter(qn("p")):
        text = "".join(node.text or "" for node in paragraph.iter(qn("t"))).strip()
        match = caption_pattern.match(text)
        if not match:
            previous_paragraph = paragraph
            continue

        label, title = match.group(1), match.group(2).strip()
        is_figure = label.startswith("图")
        style_id = style_ids["figure_caption"] if is_figure else style_ids["table_caption"]
        set_style_id(paragraph, style_id)
        ppr = ensure_ppr(paragraph)
        clean_paragraph_ppr(ppr)
        for child in list(paragraph):
            if child is not ppr:
                paragraph.remove(child)
        add_caption_runs(
            paragraph,
            label,
            title,
            caption_label_id=style_ids["caption_label"],
        )
        counts["figure" if is_figure else "table"] += 1

        if is_figure and previous_paragraph is not None:
            if previous_paragraph.find(f".//{qn('drawing')}") is not None or previous_paragraph.find(
                f".//{qn('pict')}"
            ) is not None:
                image_ppr = ensure_ppr(previous_paragraph)
                ensure_child(image_ppr, qn("keepNext"))
                sort_ppr(image_ppr)
                counts["figure_keep_next"] += 1
        previous_paragraph = paragraph

    return dict(counts)


def enable_field_updates(settings_root: etree._Element) -> None:
    update_fields = settings_root.find(qn("updateFields"))
    if update_fields is None:
        update_fields = etree.Element(qn("updateFields"))
        anchor = settings_root.find(qn("hdrShapeDefaults"))
        if anchor is not None:
            anchor.addprevious(update_fields)
        else:
            settings_root.append(update_fields)
    update_fields.set(qn("val"), "true")


def collect_texts(document_root: etree._Element) -> list[str]:
    return [
        "".join(node.text or "" for node in paragraph.iter(qn("t"))).strip()
        for paragraph in document_root.iter(qn("p"))
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    with ZipFile(args.input, "r") as source:
        styles_root = parse_xml(source.read("word/styles.xml"))
        document_root = parse_xml(source.read("word/document.xml"))
        header_root = parse_xml(source.read("word/header1.xml"))
        footer_root = parse_xml(source.read("word/footer1.xml"))
        settings_root = parse_xml(source.read("word/settings.xml"))

        before_texts = collect_texts(document_root)
        caption_style_ids = update_caption_styles(styles_root)
        header_style_id, footer_style_id = update_header_footer_styles(styles_root)
        rebuild_header(header_root, header_style_id)
        rebuild_footer(footer_root, footer_style_id)
        caption_summary = update_captions(document_root, style_ids=caption_style_ids)
        enable_field_updates(settings_root)
        after_texts = collect_texts(document_root)

    with ZipFile(args.input, "r") as source:
        with ZipFile(args.output, "w", compression=ZIP_DEFLATED) as target:
            for member in source.infolist():
                data = source.read(member.filename)
                if member.filename == "word/styles.xml":
                    data = serialize_xml(styles_root)
                elif member.filename == "word/document.xml":
                    data = serialize_xml(document_root)
                elif member.filename == "word/header1.xml":
                    data = serialize_xml(header_root)
                elif member.filename == "word/footer1.xml":
                    data = serialize_xml(footer_root)
                elif member.filename == "word/settings.xml":
                    data = serialize_xml(settings_root)
                target.writestr(member, data)

    non_caption_before = [text for text in before_texts if text and not re.match(r"^[图表]\s*\d+", text)]
    non_caption_after = [text for text in after_texts if text and not re.match(r"^[图表]\s*\d+", text)]
    print(f"output={args.output}")
    print(f"captions={caption_summary}")
    print(f"non_caption_text_unchanged={non_caption_before == non_caption_after}")
    print(f"paragraph_count_before={len(before_texts)} paragraph_count_after={len(after_texts)}")


if __name__ == "__main__":
    main()
