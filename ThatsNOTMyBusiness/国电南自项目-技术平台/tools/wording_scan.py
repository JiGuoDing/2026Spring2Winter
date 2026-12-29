# -*- coding: utf-8 -*-
"""口径扫描：检查禁用表述与必守口径。

用途：本项目的技术口径一旦写错（比如把"管理信息区（安全Ⅲ区）"写成"III 区"、
把 109.5 人月写成 110 人月），对外材料就出问题。每次改完 md / slide / html / docx / json 都跑一遍。

用法：
    python tools/wording_scan.py <文件或目录> [...]
    python tools/wording_scan.py 交付物 --ext .md,.slide,.html,.docx,.json
    python tools/wording_scan.py 交付物 --ext=.md,.docx,.json

退出码：0 干净；1 有命中或输入错误/未扫到任何文件。
"""
import io
import json
import os
import re
import sys

# 完整词组豁免（先屏蔽这些合法组合，避免跨词边界误报，如「验收口径」「平台账单」「闭环控制」）
SAFE_COMPOUNDS = (
    "验收口径",
    "平台账号",
    "平台账户",
    "平台账单",
    "后台账号",
    "后台账户",
    "租户账号",
    "租户账户",
    "管理员账号",
    "管理员账户",
    "人员账号",
    "人员账户",
    "闭环控制",
    "闭环调节",
)

# (正则, 说明, 严重度)  BAN=必须为 0；SOFT=提示
RULES = [
    (r"III\s*区|III区", "半角罗马数字，应为全角「Ⅲ区」", "BAN"),
    (r"(?<![\d.])110\s*人月", "人月口径错误，应为 109.5 人月", "BAN"),
    (r"80%\s*租户|约\s*80%\s*的租户", "应为「约 80% 的二级租户」", "BAN"),
    (r"省一半|省掉一半", "成本口径不成立", "BAN"),
    (r"14\s*号令", "只能在沿革/术语对照/参考来源里出现，不得作为现行依据（现行只写 27 号令）", "SOFT"),
    (r"(?<!接入)三区(?!域)", "分区不叫「三区」，写生产控制区/管理信息区", "BAN"),
    (r"一至四级隔离|一到四级隔离|一到四级的隔离", "应为 L0/L1/L2/L3 四档（「L0–L3 四级隔离」是正确用法）", "BAN"),
    (r"生产控制区.{0,12}(部署|运行)平台|平台.{0,8}部署在.{0,6}(Ⅰ区|Ⅱ区|生产控制区)",
     "平台不得进生产控制区", "BAN"),
    (r"回写.{0,6}(控制指令|遥控|遥调)", "平台不回写控制类指令，注意上下文是否表述为禁止", "SOFT"),
    # 文风禁词与已废除强硬准入条款（润色与对外材料共用）
    (r"利旧|纳管|兜底|收口|推倒重来|抓手|赋能|台账|闭环", "生硬词或套话，请改为具体动作与自然中文", "BAN"),
    (r"未通过(?:者)?暂缓接入|未过准入则暂缓接入|均须先过专项审批|验收标准与晋级条件|八项准入|按\s*(?:专项|八项|8\s*项)\s*清单核验|试点达标后",
     "已废除的强硬准入或否决条款，请改为开放的实施建议", "BAN"),
    (r"盘点|强关联|弱关联|全链路|轻量(?:适配)?改造|重点补齐|充分复用|平稳落地|再行核定",
     "建议检查是否可改为更具体的自然中文表述", "SOFT"),
    (r"数智化|新范式|全方位|深度融合|有机统一|打造", "空话套话", "SOFT"),
    (r"我们公司|甲方|乙方", "自称统一为我方/客户", "SOFT"),
    (r"首先|其次|综上所述|由此可见|不难看出|值得注意的是", "模板化连接词", "SOFT"),
]

DEFAULT_EXT = (".md", ".slide", ".html", ".txt")
SKIP_DIR = {".git", "node_modules", ".cache", ".slidep", "preview", "assets", "in", "out"}
SKIP_FILE = {"HANDOFF.md", "DESIGN.md", "00-任务说明.md"}


def mask_safe_compounds(text):
    masked = text
    for term in SAFE_COMPOUNDS:
        if term in masked:
            masked = masked.replace(term, "\u25a1" * len(term))
    return masked


def walk(target, exts):
    if os.path.isfile(target):
        yield target
        return
    if not os.path.isdir(target):
        raise FileNotFoundError(f"路径不存在：{target}")
    for root, dirs, files in os.walk(target):
        dirs[:] = [d for d in dirs if d not in SKIP_DIR]
        for f in sorted(files):
            if f in SKIP_FILE:
                continue
            if os.path.splitext(f)[1].lower() in exts:
                yield os.path.join(root, f)


def extract_items(path):
    """Return list of (location_label, text) from .md/.txt/.html/.docx/.json."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        from docx import Document
        doc = Document(path)
        items = []
        for i, p in enumerate(doc.paragraphs):
            if p.text.strip():
                items.append((f"P{i:03d}", p.text))
        for ti, tbl in enumerate(doc.tables, 1):
            for ri, row in enumerate(tbl.rows, 1):
                for ci, cell in enumerate(row.cells, 1):
                    txt = cell.text.replace("\n", " / ").strip()
                    if txt:
                        items.append((f"T{ti}R{ri}C{ci}", txt))
        if not items:
            raise ValueError(f"DOCX 未提取到任何正文或表格文本：{path}")
        return items
    if ext == ".json":
        with io.open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("texts"), list) or len(data["texts"]) == 0:
            raise ValueError(f"JSON 缺少非空 texts 列表：{path}")
        items = []
        for idx, t in enumerate(data["texts"]):
            if isinstance(t, dict) and isinstance(t.get("text"), str) and t["text"].strip():
                items.append((f"TXT:{t.get('id', idx)}", t["text"]))
        if not items:
            raise ValueError(f"JSON texts 列表无有效文本：{path}")
        return items
    with io.open(path, encoding="utf-8", errors="ignore") as f:
        lines = f.read().splitlines()
    return [(f"L{i}", line) for i, line in enumerate(lines, 1)]


def parse_args(argv):
    exts = DEFAULT_EXT
    targets = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--ext":
            if i + 1 >= len(argv):
                raise ValueError("--ext 后缺少扩展名列表")
            raw = argv[i + 1]
            i += 2
            exts = tuple(x if x.startswith(".") else "." + x for x in raw.split(",") if x.strip())
        elif a.startswith("--ext="):
            raw = a.split("=", 1)[1]
            i += 1
            exts = tuple(x if x.startswith(".") else "." + x for x in raw.split(",") if x.strip())
        else:
            targets.append(a)
            i += 1
    if not targets:
        targets = ["."]
    return exts, targets


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    try:
        exts, targets = parse_args(sys.argv[1:])
    except ValueError as exc:
        print(f"参数错误：{exc}")
        sys.exit(1)

    ban = soft = scanned_files = errors = 0
    for t in targets:
        try:
            paths = list(walk(t, exts))
        except OSError as exc:
            print(f"\n[ERROR] {exc}")
            errors += 1
            continue
        for path in paths:
            try:
                items = extract_items(path)
            except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
                print(f"\n[ERROR] 读取失败 {path.replace(os.sep, '/')}: {exc}")
                errors += 1
                continue
            scanned_files += 1
            hits = []
            for loc, line in items:
                masked = mask_safe_compounds(line)
                for pat, why, sev in RULES:
                    for m in re.finditer(pat, masked):
                        hits.append((loc, sev, why, m.group(0), line.strip()[:110]))
            if hits:
                print("\n=== %s ===" % path.replace("\\", "/"))
                for loc, sev, why, matched, txt in hits:
                    mark = "BAN " if sev == "BAN" else "soft"
                    print("  %-4s %-10s [%s] %s\n        %s" % (mark, loc, matched, why, txt))
                    if sev == "BAN":
                        ban += 1
                    else:
                        soft += 1

    print("\n—— 汇总：扫描 %d 个文件，错误 %d 处，BAN %d 处，soft %d 处 ——" % (scanned_files, errors, ban, soft))
    if errors or scanned_files == 0:
        print("扫描未完整执行，请检查路径、扩展名参数或文件格式。")
        sys.exit(1)
    if ban:
        print("BAN 必须清零后再交付。")
        sys.exit(1)
    if soft:
        print("soft 逐条判断：术语性三连、引用原文、表格内容可保留。")
    else:
        print("干净。")
    sys.exit(0)


if __name__ == "__main__":
    main()
