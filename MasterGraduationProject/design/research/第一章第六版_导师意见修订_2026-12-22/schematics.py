"""Hand-built, editable SVG schematics for Chapter 1 (Fig 1-2 & Fig 1-3).

Decluttered vector schematics with explicit polygon arrowheads, explicit dashed
segments, and explicit diagonal hatch lines (PyMuPDF-safe, no <marker>/<pattern>).
1 SVG unit = 1 printed PDF pt at thesis text width (480 pt ~ 169.3 mm).
"""
from __future__ import annotations

import math
from pathlib import Path
from xml.sax.saxutils import escape
import pymupdf

FONT = "Microsoft YaHei"
INK = "#1C2B3A"
SUB = "#4A5A6A"
GRAY = "#8C9AA8"
GRAY_FILL = "#F3F5F7"
BLUE = "#1B4F72"
BLUE_FILL = "#EEF4F8"
TEAL = "#0E7C6B"
TEAL_FILL = "#E8F4F1"
TEAL_HATCH = "#95C3BC"
AMBER = "#C05621"
AMBER_FILL = "#FCF2EB"
POOL_BG = "#F7FAFC"
GRID = "#CFD7DF"


def _t(x: float, y: float, text: str, size: float = 7.2, fill: str = INK,
       weight: str = "normal", anchor: str = "middle") -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size:.1f}" '
        f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(text)}</text>'
    )


def _math_sub(x: float, y: float, base: str, sub: str, size: float = 7.5,
              fill: str = INK, weight: str = "bold", hat: bool = False,
              prefix: str = "", anchor: str = "middle") -> str:
    """Explicit positioned base + subscript <text> nodes (PyMuPDF-safe)."""
    sub_size = max(5.6, size * 0.72)
    base_txt = (prefix + base) if prefix else base
    bw = sum(size * 0.62 if ch in "− " else size * 0.50 for ch in base_txt)
    sw = sum(sub_size * 0.64 if ch.isupper() else sub_size * 0.52 for ch in sub)
    gap = 1.0
    total = bw + gap + sw
    left = x - total / 2 if anchor == "middle" else x
    bx = left + bw
    sx = left + bw + gap
    out = (
        f'<text x="{bx:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size:.1f}" '
        f'font-weight="{weight}" fill="{fill}" text-anchor="end">{escape(base_txt)}</text>'
        f'<text x="{sx:.1f}" y="{y + 2.1:.1f}" font-family="{FONT}" font-size="{sub_size:.1f}" '
        f'font-weight="{weight}" fill="{fill}" text-anchor="start">{escape(sub)}</text>'
    )
    if hat:
        hx = left + (bw - (size * 0.14 if prefix else 0)) - size * 0.22
        hy = y - size * 0.90
        out += (
            f'<path d="M {hx - 2.3:.1f} {hy + 1.0:.1f} L {hx:.1f} {hy - 0.9:.1f} '
            f'L {hx + 2.3:.1f} {hy + 1.0:.1f}" fill="none" stroke="{fill}" stroke-width="0.78"/>'
        )
    return out


def _rect(x: float, y: float, w: float, h: float, fill: str = "#FFFFFF",
          stroke: str = GRAY, sw: float = 0.9, rx: float = 3.5) -> str:
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
        f'rx="{rx:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.2f}"/>'
    )


def _dashed_poly(pts: list[tuple[float, float]], stroke: str = GRAY,
                 sw: float = 0.85, dash: float = 3.2, gap: float = 2.4) -> str:
    segs = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist == 0:
            continue
        ux, uy = dx / dist, dy / dist
        pos = 0.0
        while pos < dist:
            end = min(pos + dash, dist)
            segs.append(
                f'<line x1="{x1 + ux * pos:.1f}" y1="{y1 + uy * pos:.1f}" '
                f'x2="{x1 + ux * end:.1f}" y2="{y1 + uy * end:.1f}" '
                f'stroke="{stroke}" stroke-width="{sw:.2f}"/>'
            )
            pos += dash + gap
    return "".join(segs)


def _solid_poly(pts: list[tuple[float, float]], stroke: str = INK, sw: float = 1.1) -> str:
    d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    return f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-linejoin="round"/>'


def _arrow_head(x1: float, y1: float, x2: float, y2: float,
                color: str = INK, length: float = 4.8, width: float = 3.6) -> str:
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    if dist == 0:
        return ""
    ux, uy = dx / dist, dy / dist
    px, py = -uy, ux
    bx, by = x2 - ux * length, y2 - uy * length
    return (
        f'<polygon points="{x2:.1f},{y2:.1f} '
        f'{bx + px * width / 2:.1f},{by + py * width / 2:.1f} '
        f'{bx - px * width / 2:.1f},{by - py * width / 2:.1f}" fill="{color}"/>'
    )


def _directed(pts: list[tuple[float, float]], stroke: str = INK, sw: float = 1.1,
              dashed: bool = False, start_arrow: bool = False, end_arrow: bool = True,
              arrow_len: float = 4.6, arrow_w: float = 3.6) -> str:
    adj = list(pts)
    if end_arrow and len(adj) >= 2:
        (x1, y1), (x2, y2) = adj[-2], adj[-1]
        d = math.hypot(x2 - x1, y2 - y1)
        if d > arrow_len:
            adj[-1] = (x2 - (x2 - x1) / d * (arrow_len * 0.72), y2 - (y2 - y1) / d * (arrow_len * 0.72))
    if start_arrow and len(adj) >= 2:
        (x1, y1), (x2, y2) = adj[0], adj[1]
        d = math.hypot(x2 - x1, y2 - y1)
        if d > arrow_len:
            adj[0] = (x1 + (x2 - x1) / d * (arrow_len * 0.72), y1 + (y2 - y1) / d * (arrow_len * 0.72))
    out = _dashed_poly(adj, stroke, sw) if dashed else _solid_poly(adj, stroke, sw)
    if end_arrow and len(pts) >= 2:
        out += _arrow_head(pts[-2][0], pts[-2][1], pts[-1][0], pts[-1][1], stroke, arrow_len, arrow_w)
    if start_arrow and len(pts) >= 2:
        out += _arrow_head(pts[1][0], pts[1][1], pts[0][0], pts[0][1], stroke, arrow_len, arrow_w)
    return out


def _badge_inside(cx: float, cy: float, label: str, fill: str = TEAL) -> str:
    return (
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" fill="{fill}" stroke="none"/>'
        + _t(cx, cy + 2.3, label, size=6.2, fill="#FFFFFF", weight="bold")
    )


def _hatch_rect(x: float, y: float, w: float, h: float, fill: str,
                stroke: str, hatch_color: str, step: float = 6.0, sw: float = 0.8) -> str:
    parts = [f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="1.5" fill="{fill}" stroke="none"/>']
    t = -h
    while t < w + h:
        pts = []
        for xx in (x, x + w):
            yy = (y + h) - (xx - (x + t))
            if y - 1e-6 <= yy <= y + h + 1e-6:
                pts.append((xx, yy))
        for yy in (y, y + h):
            xx = (x + t) + ((y + h) - yy)
            if x - 1e-6 <= xx <= x + w + 1e-6:
                pts.append((xx, yy))
        uniq = []
        for px, py in pts:
            if not any(math.hypot(px - qx, py - qy) < 0.2 for qx, qy in uniq):
                uniq.append((px, py))
        if len(uniq) == 2:
            parts.append(
                f'<line x1="{uniq[0][0]:.1f}" y1="{uniq[0][1]:.1f}" '
                f'x2="{uniq[1][0]:.1f}" y2="{uniq[1][1]:.1f}" '
                f'stroke="{hatch_color}" stroke-width="0.72"/>'
            )
        t += step
    parts.append(_dashed_poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], stroke, sw, 2.6, 1.8))
    return "".join(parts)


def _build_fig1_2() -> tuple[str, dict]:
    """Decluttered 2-layer architecture with zero line crossings and clean semantic links."""
    W, H = 480.0, 266.0
    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}pt" height="{H:.0f}pt" viewBox="0 0 {W:.0f} {H:.0f}">',
        f'<rect x="0" y="0" width="{W:.0f}" height="{H:.0f}" fill="#FFFFFF"/>',
    ]

    # Left external inputs
    p.append(_rect(24, 38, 64, 40, fill=BLUE_FILL, stroke=BLUE, sw=1.0, rx=4))
    p.append(_t(56, 55, "请求流 q", size=7.6, fill=INK, weight="bold"))
    p.append(_t(56, 68, "持续到达", size=6.1, fill=SUB))

    p.append(_rect(24, 170, 64, 42, fill=AMBER_FILL, stroke=AMBER, sw=1.0, rx=4))
    p.append(_t(56, 188, "异步更新流 δ", size=7.2, fill=AMBER, weight="bold"))
    p.append(_t(56, 202, "按 1.2.2 标记状态", size=5.8, fill=SUB))

    # Node 1: Algorithm 1-1
    p.append(_rect(122, 35, 160, 46, fill=TEAL_FILL, stroke=TEAL, sw=1.25, rx=4))
    p.append(_badge_inside(133, 46, "1", TEAL))
    p.append(_t(208, 50, "回答安全复用判定（算法 1-1）", size=7.3, fill=INK, weight="bold"))
    p.append(_t(202, 66, "语义校验 · 更新暴露量 · 反馈风险评分", size=5.9, fill=SUB))

    # Direct delivery
    p.append(_rect(322, 38, 80, 40, fill=BLUE_FILL, stroke=BLUE, sw=1.0, rx=4))
    p.append(_t(362, 55, "直接交付", size=7.5, fill=INK, weight="bold"))
    p.append(_t(362, 68, "跳过规划与读取", size=6.0, fill=SUB))

    # Node 2: Algorithm 1-2
    p.append(_rect(122, 102, 160, 42, fill=TEAL_FILL, stroke=TEAL, sw=1.25, rx=4))
    p.append(_badge_inside(133, 114, "2", TEAL))
    p.append(_t(208, 117, "按需局部重执行（算法 1-2）", size=7.3, fill=INK, weight="bold"))
    p.append(_t(202, 132, "依赖展开 · 复用有效结果 · 补做缺失读", size=5.9, fill=SUB))

    # Generate & deliver
    p.append(_rect(322, 103, 80, 40, fill=BLUE_FILL, stroke=BLUE, sw=1.0, rx=4))
    p.append(_t(362, 120, "生成并交付", size=7.5, fill=INK, weight="bold"))
    p.append(_t(362, 133, "汇总证据输出回答", size=6.0, fill=SUB))

    # External read-only sources (routed cleanly ABOVE row 2 directly to Alg 1-2)
    p.append(_rect(412, 103, 58, 40, fill="#FFFFFF", stroke=GRAY, sw=0.95, rx=4))
    p.append(_t(441, 120, "外部只读源", size=7.0, fill=INK, weight="bold"))
    p.append(_t(441, 133, "库表 · 知识库", size=5.8, fill=SUB))

    # Main solid request flows
    p.append(_directed([(88, 58), (122, 58)], stroke=INK, sw=1.25))
    p.append(_directed([(282, 58), (322, 58)], stroke=INK, sw=1.25))
    p.append(_t(302, 53, "通过", size=6.1, fill=TEAL, weight="bold"))
    p.append(_directed([(202, 81), (202, 102)], stroke=INK, sw=1.25))
    p.append(_t(208, 94, "未命中 / 拒用", size=5.9, fill=SUB, anchor="start"))
    p.append(_directed([(282, 123), (322, 123)], stroke=INK, sw=1.25))

    # External read-only source <-> Alg 1-2 (zero crossings)
    p.append(_directed([(268, 102), (268, 90), (441, 90), (441, 103)],
                       stroke=BLUE, sw=0.95, start_arrow=True, end_arrow=True, arrow_len=4.0, arrow_w=3.2))
    p.append(_t(360, 86, "仅读缺失步骤", size=5.8, fill=BLUE))

    # Feedback dashed loop (muted gray)
    p.append(_directed([(362, 38), (362, 22), (202, 22), (202, 35)], stroke=GRAY, sw=0.85, dashed=True))
    p.append(_t(282, 17, "交付后可观察一致性反馈", size=5.9, fill=SUB))

    # Shared Unified Capacity Cache Pool
    p.append(_rect(112, 166, 358, 68, fill=POOL_BG, stroke=BLUE, sw=1.05, rx=4.5))
    p.append(_t(122, 179, "统一容量异质缓存池  P(M) ≤ K", size=7.2, fill=BLUE, weight="bold", anchor="start"))

    # Subtle group frame enclosing all 4 cache object cards
    p.append(_rect(118, 186, 244, 36, fill="#FFFFFF", stroke=GRID, sw=0.7, rx=3.5))
    cards = ["参数化计划", "检索证据包", "只读工具结果", "最终回答"]
    cw, ch, gap, cx0, cy0 = 55.0, 28.0, 5.3, 122.0, 190.0
    for idx, label in enumerate(cards):
        cx = cx0 + idx * (cw + gap)
        p.append(_rect(cx, cy0, cw, ch, fill="#FFFFFF", stroke=GRAY, sw=0.85, rx=3.0))
        p.append(_t(cx + cw / 2, cy0 + 17.5, label, size=6.5, fill=INK, weight="bold"))

    # Alg 1-3 acting on entire 4-object group
    p.append(_rect(374, 176, 88, 48, fill=TEAL_FILL, stroke=TEAL, sw=1.25, rx=4))
    p.append(_badge_inside(384, 187, "3", TEAL))
    p.append(_t(423, 191, "准入与淘汰", size=7.2, fill=INK, weight="bold"))
    p.append(_t(418, 205, "算法 1-3（改进 GDSF）", size=5.9, fill=TEAL, weight="bold"))
    p.append(_t(418, 216, "重算估值 · 共享分摊", size=5.6, fill=SUB))
    p.append(_directed([(374, 204), (362, 204)], stroke=TEAL, sw=1.05, arrow_len=4.0, arrow_w=3.2))

    # Pool interaction links
    p.append(_directed([(202, 144), (202, 166)], stroke=TEAL, sw=1.0, start_arrow=True, end_arrow=True, arrow_len=4.0, arrow_w=3.2))
    p.append(_t(196, 158, "查 / 复用中间结果", size=5.7, fill=TEAL, anchor="end"))
    # Candidate answer lookup with concise semantic label
    p.append(_directed([(122, 69), (102, 69), (102, 180), (112, 180)], stroke=GRAY, sw=0.85, start_arrow=True, end_arrow=True, arrow_len=3.8, arrow_w=3.0))
    p.append(_t(97, 134, "查候选回答", size=5.6, fill=SUB, anchor="end"))
    # Write-back directly into Alg 1-3
    p.append(_directed([(362, 143), (362, 156), (418, 156), (418, 176)], stroke=BLUE, sw=1.0))
    p.append(_t(390, 153, "新结果写回", size=5.7, fill=BLUE))

    # Async update arrow (solid amber into pool) + outer-left epoch reset (ZERO crossing with request line!)
    p.append(_directed([(88, 191), (112, 191)], stroke=AMBER, sw=1.15))
    p.append(_t(56, 222, "不主动触发重算", size=5.8, fill=AMBER))
    p.append(_directed([(24, 184), (11, 184), (11, 12), (170, 12), (170, 35)], stroke=AMBER, sw=0.85, dashed=True))
    p.append(_t(88, 9, "开启新反馈轮次", size=5.7, fill=AMBER))

    # Clean bottom legend matching exact line styles and colors
    ly = 252.0
    items = [
        (16, "solid", INK, "主请求路径"),
        (88, "dash_gray", GRAY, "一致性反馈"),
        (164, "dash_amber", AMBER, "反馈轮次重置"),
        (246, "box", TEAL, "本文核心机制"),
        (324, "box", BLUE, "缓存池与交付"),
        (402, "box", AMBER, "异步更新"),
    ]
    for lx, kind, col, label in items:
        if kind == "solid":
            p.append(_directed([(lx, ly - 2), (lx + 14, ly - 2)], stroke=col, sw=1.2, arrow_len=3.6, arrow_w=2.8))
        elif kind.startswith("dash"):
            p.append(_directed([(lx, ly - 2), (lx + 14, ly - 2)], stroke=col, sw=0.85, dashed=True, arrow_len=3.6, arrow_w=2.8))
        else:
            fl = TEAL_FILL if col == TEAL else (BLUE_FILL if col == BLUE else AMBER_FILL)
            p.append(_rect(lx, ly - 6.0, 11.5, 7.8, fill=fl, stroke=col, sw=0.9, rx=1.6))
        p.append(_t(lx + 17, ly + 0.6, label, size=5.9, fill=SUB, anchor="start"))

    p.append("</svg>")
    meta = {
        "type": "vector_schematic",
        "width_pt": W,
        "height_pt": H,
        "notes": "机制总体设计示意；外部只读源直接连向算法 1-2，轮次重置零交叉；三项机制分项验证。",
    }
    return "\n".join(p), meta


def _build_fig1_3() -> tuple[str, dict]:
    """Decluttered aligned cost substitution bars with clean subscript typography."""
    W, H = 480.0, 152.0
    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}pt" height="{H:.0f}pt" viewBox="0 0 {W:.0f} {H:.0f}">',
        f'<rect x="0" y="0" width="{W:.0f}" height="{H:.0f}" fill="#FFFFFF"/>',
    ]
    x0 = 104.0
    cols = [
        ("规划", 70.0, 20.0),
        ("知识检索", 98.0, 98.0),
        ("SQL 总额", 96.0, 22.0),
        ("回答生成", 88.0, 88.0),
    ]
    xs = [x0]
    for _, full_w, _ in cols:
        xs.append(xs[-1] + full_w)
    x_end = xs[-1]

    statuses = ["已驻留", "证据缺失", "已驻留", "需生成"]
    st_cols = [TEAL, SUB, TEAL, SUB]
    for i, ((cname, full_w, _), st, sc) in enumerate(zip(cols, statuses, st_cols)):
        p.append(_t(xs[i] + full_w / 2, 18, f"{cname}（{st}）", size=6.9, fill=sc, weight="bold" if sc == TEAL else "normal"))

    for gx in xs:
        p.append(_dashed_poly([(gx, 24), (gx, 118)], GRID, 0.65, 2.2, 2.0))

    y1, bh = 28.0, 30.0
    p.append(_t(x0 - 10, y1 + 18, "忽略驻留状态", size=7.2, fill=INK, weight="bold", anchor="end"))
    r1_specs = [
        ("t", "p", BLUE_FILL, BLUE),
        ("t", "RAG", GRAY_FILL, GRAY),
        ("t", "s", BLUE_FILL, BLUE),
        ("t", "g", GRAY_FILL, GRAY),
    ]
    for i, (base, sub, fl, sk) in enumerate(r1_specs):
        full_w = cols[i][1]
        p.append(_rect(xs[i], y1, full_w, bh, fill=fl, stroke=sk, sw=0.95, rx=1.5))
        p.append(_math_sub(xs[i] + full_w / 2, y1 + 18.0, base, sub, size=7.5, fill=INK, weight="bold", hat=True))

    for i in (0, 2):
        cx = xs[i] + cols[i][2] / 2
        p.append(_directed([(cx, y1 + bh + 1), (cx, 83)], stroke=TEAL, sw=1.0, arrow_len=4.0, arrow_w=3.2))
        p.append(_t(cx + 7, 74, "命中开销", size=5.9, fill=TEAL, anchor="start"))

    y2 = 84.0
    p.append(_t(x0 - 10, y2 + 18, "考虑驻留状态", size=7.2, fill=TEAL, weight="bold", anchor="end"))

    # Col 0: h_p + hatched gap with proper math subscript Δ_p
    p.append(_rect(xs[0], y2, cols[0][2], bh, fill=TEAL_FILL, stroke=TEAL, sw=1.2, rx=1.5))
    p.append(_math_sub(xs[0] + cols[0][2] / 2, y2 + 17.5, "h", "p", size=7.0, fill=TEAL, weight="bold"))
    gw0 = cols[0][1] - cols[0][2]
    p.append(_hatch_rect(xs[0] + cols[0][2], y2, gw0, bh, "#F3FAF8", "#73A8A0", TEAL_HATCH, step=6.0, sw=0.8))
    p.append(_t(xs[0] + cols[0][2] + gw0 / 2 - 7, y2 + bh + 10.5, "避免高估", size=5.9, fill=TEAL, weight="bold"))
    p.append(_math_sub(xs[0] + cols[0][2] + gw0 / 2 + 11, y2 + bh + 10.5, "Δ", "p", size=6.1, fill=TEAL, weight="bold"))

    # Col 1: unchanged RAG (muted)
    p.append(_rect(xs[1], y2, cols[1][1], bh, fill=GRAY_FILL, stroke=GRAY, sw=0.95, rx=1.5))
    p.append(_math_sub(xs[1] + cols[1][1] / 2, y2 + 17.5, "t", "RAG", size=7.5, fill=SUB, weight="bold", hat=True))

    # Col 2: h_s + hatched gap with proper math subscript Δ_s
    p.append(_rect(xs[2], y2, cols[2][2], bh, fill=TEAL_FILL, stroke=TEAL, sw=1.2, rx=1.5))
    p.append(_math_sub(xs[2] + cols[2][2] / 2, y2 + 17.5, "h", "s", size=7.0, fill=TEAL, weight="bold"))
    gw2 = cols[2][1] - cols[2][2]
    p.append(_hatch_rect(xs[2] + cols[2][2], y2, gw2, bh, "#F3FAF8", "#73A8A0", TEAL_HATCH, step=6.0, sw=0.8))
    p.append(_t(xs[2] + cols[2][2] + gw2 / 2 - 7, y2 + bh + 10.5, "避免高估", size=5.9, fill=TEAL, weight="bold"))
    p.append(_math_sub(xs[2] + cols[2][2] + gw2 / 2 + 11, y2 + bh + 10.5, "Δ", "s", size=6.1, fill=TEAL, weight="bold"))

    # Col 3: unchanged generation (muted)
    p.append(_rect(xs[3], y2, cols[3][1], bh, fill=GRAY_FILL, stroke=GRAY, sw=0.95, rx=1.5))
    p.append(_math_sub(xs[3] + cols[3][1] / 2, y2 + 17.5, "t", "g", size=7.5, fill=SUB, weight="bold", hat=True))

    # Compact - h_a tag
    ha_w = 34.0
    ya = 128.0
    p.append(_rect(x_end - ha_w, ya, ha_w, 17, fill=AMBER_FILL, stroke=AMBER, sw=0.95, rx=1.8))
    p.append(_math_sub(x_end - ha_w / 2, ya + 10.6, "h", "a", size=6.8, fill=AMBER, weight="bold", prefix="− "))
    p.append(_t(x_end - ha_w - 7, ya + 11.2, "两排均扣除回答直接返回开销：", size=6.2, fill=SUB, anchor="end"))

    p.append("</svg>")
    meta = {
        "type": "vector_schematic",
        "width_pt": W,
        "height_pt": H,
        "symbolic": True,
        "notes": "串行成本符号化概念示意；条段长度不代表实测比例，已显式扣除直接返回开销 h_a。",
    }
    return "\n".join(p), meta


def _export(svg_text: str, stem: Path) -> None:
    stem.with_suffix(".svg").write_bytes(svg_text.encode("utf-8"))
    with pymupdf.open(stream=svg_text.encode("utf-8"), filetype="svg") as svg_doc:
        pdf_bytes = svg_doc.convert_to_pdf()
    stem.with_suffix(".pdf").write_bytes(pdf_bytes)
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf_doc:
        pix = pdf_doc[0].get_pixmap(dpi=300, alpha=False)
        pix.save(str(stem.with_suffix(".png")))


def render_schematics(out_dir: Path) -> dict[int, dict]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta: dict[int, dict] = {}
    for idx, builder in ((2, _build_fig1_2), (3, _build_fig1_3)):
        svg_text, info = builder()
        _export(svg_text, out_dir / f"fig1-{idx}")
        meta[idx] = info
    return meta


if __name__ == "__main__":
    import sys
    dest = Path(sys.argv[1]).resolve()
    res = render_schematics(dest)
    print("Rendered schematics:", list(res.keys()), "->", dest)
