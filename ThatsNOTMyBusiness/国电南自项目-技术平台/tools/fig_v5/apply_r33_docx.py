# -*- coding: utf-8 -*-
"""Safely apply Round 33 edits to a working copy of 多租户平台架构设计方案.docx.

Guarantees:
- Only operates on the working copy path passed on argv (never blindly touches live docx).
- Preserves bookmarks (_Toc*), P1 page break, P32 section break, headers/footers,
  Fig 3 exact wp:extent/a:ext, Fig 4/5 existing docPr.id (5, 4), and Table 11 column widths.
- Replaces image4.png bytes with updated Fig 4 PNG; adds image6.png with a free rId (rId17),
  unique wp:docPr.id=6, fresh paraId/anchorId/editId, keepNext=True, and Caption (af7) style.
"""
import copy
import hashlib
import io
import os
import random
import shutil
import sys
import zipfile
from xml.etree import ElementTree as ET

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu
from PIL import Image

DELIV_DIR = r"q:\workspace\2026Spring2Winter\ThatsNOTMyBusiness\国电南自项目-技术平台\交付物"
SRC_DOCX = os.path.join(DELIV_DIR, "多租户平台架构设计方案.docx")
BACKUP_DOCX = os.path.join(DELIV_DIR, "多租户平台架构设计方案 - 1229-第八章润色与图6增补前副本.docx")
SCRATCH = r"C:\Users\48520\.gemini\antigravity\brain\a30d4219-a74d-4aa3-acdc-9cc361b82c18\scratch\r33"
WORK_DOCX = os.path.join(SCRATCH, "work_r33.docx")
FIG4_PNG = os.path.join(SCRATCH, "fig4_v5_r33.png")
FIG6_PNG = os.path.join(SCRATCH, "fig6_v5_final.png")

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"
WP14_NS = "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

EXPECTED_OLD_MD5 = {
    "word/media/image1.png": "1c1bf9204e267fb43dec884c34faa1c2",
    "word/media/image2.png": "dc51ca14cc92cb7033d032ec62dc533d",
    "word/media/image3.png": "be68d0acc6b7f4c248c04bc1696a0fef",
    "word/media/image5.png": "67ab2e199f9de0fc6084c8015f19deff",
}


def md5_hex(b):
    return hashlib.md5(b).hexdigest()


def rand_hex8(existing):
    while True:
        val = f"{random.randint(0x10000000, 0x7FFFFFFF):08X}"
        if val not in existing:
            existing.add(val)
            return val


def collect_para_ids(doc_elem):
    ids = set()
    for el in doc_elem.iter():
        for attr in (f"{{{W14_NS}}}paraId", f"{{{WP14_NS}}}anchorId", f"{{{WP14_NS}}}editId"):
            v = el.get(attr)
            if v:
                ids.add(v)
    return ids


def replace_para_text_safe(p, new_text, assert_contains=None):
    """Replace paragraph visible text while preserving pPr, bookmarks, and first run rPr."""
    if assert_contains:
        assert assert_contains in p.text, f"Expected {assert_contains!r} in paragraph, got: {p.text!r}"
    p_el = p._p
    runs = p_el.findall(qn("w:r"))
    if not runs:
        r = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.text = new_text
        if new_text.startswith(" ") or new_text.endswith(" "):
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        r.append(t)
        p_el.append(r)
        return

    # Find first run that contains a w:t (skip runs with breaks/drawings/fields)
    text_runs = []
    for r in runs:
        has_special = any(
            r.find(qn(tag)) is not None
            for tag in ("w:br", "w:drawing", "w:fldChar", "w:instrText", "w:tab")
        )
        t_els = r.findall(qn("w:t"))
        if t_els and not has_special:
            text_runs.append((r, t_els))

    assert text_runs, f"No safe text run found in paragraph: {p.text!r}"
    first_r, first_ts = text_runs[0]
    first_ts[0].text = new_text
    if new_text.startswith(" ") or new_text.endswith(" "):
        first_ts[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for extra_t in first_ts[1:]:
        extra_t.text = ""
    for _, ts in text_runs[1:]:
        for t in ts:
            t.text = ""


def replace_substr_in_para(p, old, new):
    assert old in p.text, f"Substring {old!r} not found in: {p.text!r}"
    replace_para_text_safe(p, p.text.replace(old, new, 1))


def replace_cell_text_safe(cell, new_text, assert_contains=None):
    assert len(cell.paragraphs) == 1, f"Expected single-para cell, got {len(cell.paragraphs)}: {cell.text!r}"
    replace_para_text_safe(cell.paragraphs[0], new_text, assert_contains=assert_contains)


def clone_para_after(ref_p, new_text, existing_ids):
    new_el = copy.deepcopy(ref_p._p)
    # Remove any bookmarks/drawing/breaks inside clone
    for tag in ("w:bookmarkStart", "w:bookmarkEnd"):
        for b in list(new_el.findall(qn(tag))):
            new_el.remove(b)
    # Assign fresh w14:paraId & textId
    new_el.set(f"{{{W14_NS}}}paraId", rand_hex8(existing_ids))
    new_el.set(f"{{{W14_NS}}}textId", "77777777")
    # Put single clean run preserving first run rPr
    old_runs = list(new_el.findall(qn("w:r")))
    rpr_copy = None
    if old_runs:
        first_rpr = old_runs[0].find(qn("w:rPr"))
        if first_rpr is not None:
            rpr_copy = copy.deepcopy(first_rpr)
    for r in old_runs:
        new_el.remove(r)
    r_el = OxmlElement("w:r")
    if rpr_copy is not None:
        r_el.append(rpr_copy)
    t_el = OxmlElement("w:t")
    t_el.text = new_text
    r_el.append(t_el)
    new_el.append(r_el)
    ref_p._p.addnext(new_el)
    from docx.text.paragraph import Paragraph
    return Paragraph(new_el, ref_p._parent)


def insert_fig6_before(anchor_p, img_ref_p, cap_ref_p, r_id, cx, cy, caption_text, existing_ids):
    """Clone image paragraph (P146) and caption paragraph (P147) immediately before anchor_p."""
    img_el = copy.deepcopy(img_ref_p._p)
    img_el.set(f"{{{W14_NS}}}paraId", rand_hex8(existing_ids))
    img_el.set(f"{{{W14_NS}}}textId", "77777777")

    # Update wp:inline anchorId/editId, extent, docPr, blip r:embed, a:ext
    for inl in img_el.findall(".//" + qn("wp:inline")):
        if f"{{{WP14_NS}}}anchorId" in inl.attrib:
            inl.set(f"{{{WP14_NS}}}anchorId", rand_hex8(existing_ids))
        if f"{{{WP14_NS}}}editId" in inl.attrib:
            inl.set(f"{{{WP14_NS}}}editId", rand_hex8(existing_ids))
    for ext in img_el.findall(".//" + qn("wp:extent")):
        ext.set("cx", str(cx))
        ext.set("cy", str(cy))
    for docpr in img_el.findall(".//" + qn("wp:docPr")):
        docpr.set("id", "6")
        docpr.set("name", "Picture 6")
        docpr.set("descr", caption_text)
    for cnv in img_el.findall(".//" + qn("pic:cNvPr")):
        cnv.set("id", "0")
        cnv.set("name", "image6.png")
    for blip in img_el.findall(".//" + qn("a:blip")):
        blip.set(f"{{{R_NS}}}embed", r_id)
    for aext in img_el.findall(".//" + qn("a:ext")):
        if aext.get("cx") and aext.get("cy"):
            aext.set("cx", str(cx))
            aext.set("cy", str(cy))

    cap_el = copy.deepcopy(cap_ref_p._p)
    cap_el.set(f"{{{W14_NS}}}paraId", rand_hex8(existing_ids))
    cap_el.set(f"{{{W14_NS}}}textId", "77777777")
    for tag in ("w:bookmarkStart", "w:bookmarkEnd"):
        for b in list(cap_el.findall(qn(tag))):
            cap_el.remove(b)
    old_runs = list(cap_el.findall(qn("w:r")))
    rpr_copy = None
    if old_runs and old_runs[0].find(qn("w:rPr")) is not None:
        rpr_copy = copy.deepcopy(old_runs[0].find(qn("w:rPr")))
    for r in old_runs:
        cap_el.remove(r)
    r_el = OxmlElement("w:r")
    if rpr_copy is not None:
        r_el.append(rpr_copy)
    t_el = OxmlElement("w:t")
    t_el.text = caption_text
    r_el.append(t_el)
    cap_el.append(r_el)

    anchor_p._p.addprevious(img_el)
    anchor_p._p.addprevious(cap_el)


def main():
    locks = [f for f in os.listdir(DELIV_DIR) if f.startswith("~$")]
    assert not locks, f"Word lock files present: {locks}"
    os.makedirs(SCRATCH, exist_ok=True)

    # Create backup once (do not overwrite existing backup if re-run)
    if not os.path.exists(BACKUP_DOCX):
        shutil.copy2(SRC_DOCX, BACKUP_DOCX)
        print(f"BACKUP CREATED: {BACKUP_DOCX} ({os.path.getsize(BACKUP_DOCX)} bytes)")
    else:
        print(f"BACKUP EXISTS:  {BACKUP_DOCX} ({os.path.getsize(BACKUP_DOCX)} bytes)")

    # Always start cleanly from BACKUP_DOCX into WORK_DOCX
    shutil.copy2(BACKUP_DOCX, WORK_DOCX)

    # Load Fig 4 & Fig 6 bytes and verify dimensions
    with open(FIG4_PNG, "rb") as f:
        fig4_bytes = f.read()
    with Image.open(io.BytesIO(fig4_bytes)) as im:
        assert im.size == (2400, 1579), f"Fig 4 size wrong: {im.size}"
    with open(FIG6_PNG, "rb") as f:
        fig6_bytes = f.read()
    with Image.open(io.BytesIO(fig6_bytes)) as im:
        assert im.size == (2400, 800), f"Fig 6 size wrong: {im.size}"

    # Apply XML & text edits via python-docx
    doc = Document(WORK_DOCX)
    existing_ids = collect_para_ids(doc.element.body)

    # Capture references BEFORE any insertion shifts paragraph indices
    def find_para(prefix, style=None):
        hits = [
            p for p in doc.paragraphs
            if p.text.strip().startswith(prefix)
            and (style is None and not (p.style and p.style.name.lower().startswith("toc")) or (p.style and p.style.name == style))
        ]
        assert len(hits) == 1, f"Expected 1 paragraph starting with {prefix!r} (style={style}), got {len(hits)}"
        return hits[0]

    # ---- Ch.1-7 targeted fixes ----
    p36 = find_para("本多租户平台全部组件部署在管理信息区")
    replace_substr_in_para(
        p36,
        "常规业务请求在数据面直接流转，控制面短暂故障不影响已开通租户持续运行。",
        "日常业务请求在数据面直接处理；控制面短暂不可用时，已就绪服务可在既有授权有效期内继续运行。",
    )

    p60 = find_para("• 请求鉴权路径：")
    replace_substr_in_para(
        p60,
        "再逐层执行限流、RBAC、上下文注入与 RLS 兜底",
        "再依次执行限流、租户上下文注入和 RBAC 鉴权，最后由数据库按行级安全策略再次校验",
    )

    p84 = find_para("• 模式 B（独占部署）：")
    replace_substr_in_para(p84, "L2/L3 强隔离系统", "L2 或 L3 隔离系统")
    replace_substr_in_para(p84, "准备底层资源后回调纳管", "准备好底层资源后通过回调接口交由平台统一管理")

    p86 = find_para("上述三种模式中，面向模式 B 重算力独占能力")
    replace_substr_in_para(p86, "留待接入盘点阶段核对后录入", "在确定接入清单时逐项核对并录入")

    p110 = find_para("3. 第三道防线（数据层）：")
    replace_substr_in_para(p110, "数据库引擎级行级安全策略（RLS）兜底拦截。", "数据库引擎级行级安全策略（RLS）再次校验并限制可访问的数据行。")

    p119 = find_para("除人员角色与数据权限外，所有访问请求进入业务服务前")
    replace_substr_in_para(
        p119,
        "租户冻结或注销时，平台停止该租户相关业务访问、外部接口与后台任务，无需逐个停用人员账号；",
        "租户冻结或注销时，平台停止该租户相关业务访问、外部接口与后台任务，无需逐个停用人员账号（常规与控制面短暂不可用时的撤权生效边界见第七章（二））；",
    )

    p131 = find_para("• 第四步（引擎兜底）：")
    replace_para_text_safe(
        p131,
        "• 第四步（存储层校验）：由数据库 RLS、桶策略和向量库标签过滤分别限制相应数据访问，并配合集群层默认拒绝网络策略阻断跨租户直连。",
    )

    p139 = find_para("平台将底层资源与上层订购服务分开管理：")
    replace_substr_in_para(p139, "平台仅维护订购台账与", "平台仅维护服务订购记录与")

    p152 = find_para("• 虚拟集群强隔离（vCluster 0.37 LTS）：")
    replace_substr_in_para(
        p152,
        "为 B 类及强隔离租户提供独立 API Server 与 CRD 空间，成本显著低于独立物理集群；因 0.38 版本许可收紧，锁定 0.37 LTS（EOL 2028-04）。",
        "为适用 L3 隔离的租户提供独立 API Server 与 CRD 空间，可减少独立物理集群的建设与维护成本；满足第五章（一）规定的强制物理隔离条件时禁用 vCluster，改用独立物理集群。因 0.38 版本许可收紧，锁定 0.37 LTS（EOL 2028-04）。",
    )

    p156 = find_para("数据隔离形态由租户档位自动决定")
    replace_substr_in_para(p156, "并由数据库 RLS 兜底；", "并由数据库同步执行 RLS 策略；")

    p159 = find_para("• 关系型数据库（达梦 DM8 / 人大金仓 KingbaseES V9）：")
    replace_substr_in_para(
        p159,
        "L1 场景开启引擎级 RLS 兜底；开工前须实测达梦 RLS 的会话/事务上下文作用域，以确定连接池复用策略。",
        "L1 场景启用数据库引擎级 RLS 策略；连接池的复用方式可结合目标环境中达梦或金仓 RLS 上下文的实际作用范围确定。",
    )

    p161 = find_para("• 国产商业中间件：")
    replace_para_text_safe(
        p161,
        "• 国产商业中间件：部分国产缓存和消息中间件的公开资料对多租户隔离机制介绍较少。选型与试点阶段可结合厂商提供的技术说明和实际运行情况，核验租户间的访问限制与故障隔离表现（试点关注重点见第八章（三））。",
    )

    p169 = find_para("根据上述预检结果，调整流程自动分流为两类：")
    replace_substr_in_para(p169, "重量级（强关联）运维协同流程", "重量级运维协同流程")
    replace_substr_in_para(p169, "完成划池、扩容或受控迁移后回调纳管", "完成资源池划分、扩容或受控迁移后通过回调接口更新平台资源配置并交由平台管理")
    replace_substr_in_para(p169, "轻量级（弱关联）流程", "轻量级线上自动流程")

    p177 = find_para("控制面短暂不可用时，已就绪服务在既有令牌与本地授权配置有效期内持续运行")
    replace_substr_in_para(
        p177,
        "冻结撤销的最大生效时延须在上线前实测。故障隔离分三层独立验收：",
        "冻结与撤销权限的最长生效时延需在目标生产环境中实测确认。故障隔离可按三层分别验证：",
    )
    replace_substr_in_para(
        p177,
        "原型验证与演练统一采用 Chaos Mesh 做标准化故障注入",
        "原型验证与运行演练可采用 Chaos Mesh 进行标准化故障注入",
    )

    # Preserve _Toc bookmarks on P178 and P180!
    p178 = find_para("（三）全链路租户级可观测", style="Heading 2")
    replace_para_text_safe(p178, "（三）租户级运行观测")

    p180 = find_para("（四）不可篡改安全审计", style="Heading 2")
    replace_para_text_safe(p180, "（四）安全审计与防篡改校验")

    # ---- Tables 1–10 targeted fixes ----
    t1 = doc.tables[0]
    replace_cell_text_safe(t1.rows[1].cells[2], t1.rows[1].cells[2].text.replace("跨平台服务订购台账", "跨平台服务订购记录"), assert_contains="跨平台服务订购台账")

    t3 = doc.tables[2]
    replace_cell_text_safe(t3.rows[7].cells[3], t3.rows[7].cells[3].text.replace("经接入盘点后登记", "核对接入清单后登记"), assert_contains="经接入盘点后登记")

    t6 = doc.tables[5]
    replace_cell_text_safe(
        t6.rows[5].cells[2],
        t6.rows[5].cells[2].text.replace("提交镜像与配置至租户专属 Git 仓", "将镜像推送至租户 Harbor 项目，将部署配置提交至租户专属 Git 仓"),
        assert_contains="提交镜像与配置至租户专属 Git 仓",
    )

    t8 = doc.tables[7]
    replace_cell_text_safe(t8.rows[0].cells[3], "存储层访问控制", assert_contains="底层兜底机制")
    replace_cell_text_safe(
        t8.rows[5].cells[1],
        t8.rows[5].cells[1].text.replace("平台公共知识库单打公共只读标记", "平台公共知识库单独标记为公共只读"),
        assert_contains="平台公共知识库单打公共只读标记",
    )

    t9 = doc.tables[8]
    replace_cell_text_safe(
        t9.rows[4].cells[1],
        "独立 Kubernetes 集群或 vCluster 0.37 LTS（满足第五章（一）强制物理隔离条件时仅采用独立物理集群）、独立控制面、独立网络平面与防火墙策略",
        assert_contains="vCluster 0.37 LTS",
    )
    replace_cell_text_safe(
        t9.rows[4].cells[3],
        t9.rows[4].cells[3].text.replace("落于独立或虚拟集群", "落于独立物理集群或符合条件的虚拟集群"),
        assert_contains="落于独立或虚拟集群",
    )

    t10 = doc.tables[9]
    replace_cell_text_safe(t10.rows[1].cells[0], "第一层 · 编排层配额控制", assert_contains="内核强拦截")
    replace_cell_text_safe(
        t10.rows[3].cells[4],
        t10.rows[3].cells[4].text.replace("须在国产芯片节点实测限流精度", "建议在目标国产芯片节点验证限流精度"),
        assert_contains="须在国产芯片节点实测限流精度",
    )

    # ---- Chapter 8 rewrite + Fig 6 + Table 11 ----
    p182 = find_para("八、落地实施与演进路径")
    p183 = find_para("为确保多租户架构平稳落地、投入可控")
    p184 = find_para("（一）现有底座复用与改造范围")
    p185 = find_para("• 直接利旧与核验：")
    p186 = find_para("• 轻量适配改造：")
    p187 = find_para("• 控制面重点补齐：")
    p188 = find_para("（二）分期建设与推广路径")
    p189 = find_para("平台建设分为三期推进（表 11）")
    p190 = find_para("表 11　分期建设范围与验收标准")
    p191 = find_para("（三）试点验证与上线条件")
    p192 = find_para("1. 现网条件核查：")
    p193 = find_para("2. 演示原型与业务流程验证：")
    p194 = find_para("3. 数据库与国产中间件准入实测：")
    p195 = find_para("4. 运行保障演练与分批推广：")

    # Grab Fig 5 image & caption paragraphs as exact styling templates
    p146_img = [p for p in doc.paragraphs if p.text.strip() == "" and p._p.findall(".//" + qn("wp:docPr")) and p._p.findall(".//" + qn("wp:docPr"))[0].get("id") == "4"]
    assert len(p146_img) == 1, f"Expected Fig 5 image paragraph (docPr id=4), got {len(p146_img)}"
    p146_img = p146_img[0]
    p147_cap = find_para("图 5　L0–L3 隔离方案总览")

    replace_para_text_safe(p182, "八、平台建设与演进路径")
    p182.paragraph_format.page_break_before = True
    replace_para_text_safe(
        p183,
        "多租户平台依托睿思数智底座分期建设。建议先选择集团内一家区域公司，在其两个业务板块及下属场站开展生产试点，通过首批共享应用检验租户开通、人员授权和日常业务办理情况，重点观察租户间的数据隔离效果及单个应用异常时的影响范围，再结合试点情况逐步向其他区域公司和业务板块推广。",
    )
    replace_para_text_safe(p184, "（一）现有系统的沿用与改造")
    replace_para_text_safe(
        p185,
        "• 现有基础设施：继续使用集团 IAM 的人员和组织信息；对于现有容器资源池、按业务板块划分的独立数据库、缓存与消息中间件以及对象存储，结合软件版本、可用容量和租户隔离能力，明确哪些可直接沿用，哪些需调整配置或改造。",
    )
    replace_para_text_safe(
        p186,
        "• 门户、待办与运行监控：平台管理门户和业务门户共用一个固定域名，按访问路径区分入口；应用列表和待办事项按用户当前租户与授权组织范围展示；监控指标与日志补充租户及成本中心标识，便于各单位查询资源用量与核算分摊成本。",
    )
    replace_para_text_safe(
        p187,
        "• 多租户控制面与应用接入：建设多租户控制面与接入适配层，实现租户档案、四项指标定档、服务目录与两阶段开通；业务请求经统一网关接入，在网关、业务服务与数据访问层逐层校验权限，配套数据权限适配 SDK、三层配额控制、配置偏差自动修正以及防篡改安全审计。",
    )
    replace_para_text_safe(p188, "（二）分期建设与推广路径")
    replace_para_text_safe(
        p189,
        "平台拟分三期建设。一期围绕首批共享应用开展生产试点，二期向更多区域公司和业务板块推广，三期根据核心业务和外部合作方的隔离需求，扩展独占资源和独立部署能力。各期演进路径见图 6，建设内容见表 11。",
    )
    p189_b = clone_para_after(
        p189,
        "三期建设安排针对整个平台。每个租户仍按第三章（三）所述流程分两阶段开通，先创建基础资源并启用统一门户、统一待办，再开通所选的应用和服务。一期试点完整采用第五章规定的 L1 生产安全基线；对需要 L2 或 L3 隔离的业务，从接入时起即按相应等级配置运行环境。各期建设周期和人员投入，可结合现有设施情况、首批应用改造工作量及国产软硬件实测结果估算。",
        existing_ids,
    )
    # Slightly tighten Ch8(1)-(2) line spacing (1.5 -> 1.35) so Page 31 holds all prose before Fig 6
    for _p in (p183, p185, p186, p187, p189, p189_b):
        _p.paragraph_format.line_spacing = 1.35
        _p.paragraph_format.space_after = Emu(38100)  # 3 pt

    # Check free rId dynamically in document.xml.rels
    with zipfile.ZipFile(WORK_DOCX, "r") as zin:
        rels_xml = ET.fromstring(zin.read("word/_rels/document.xml.rels"))
        used_rids = {el.get("Id") for el in rels_xml}
    rid_num = 1
    while f"rId{rid_num}" in used_rids:
        rid_num += 1
    new_rid = f"rId{rid_num}"
    print(f"NEW FIG6 rId={new_rid}, media=word/media/image6.png")

    # Insert Fig 6 image + caption right before Table 11 caption (p190)
    insert_fig6_before(
        p190,
        p146_img,
        p147_cap,
        r_id=new_rid,
        cx=5184000,
        cy=1728000,
        caption_text="图 6　多租户平台分期建设与演进路径示意图",
        existing_ids=existing_ids,
    )

    replace_para_text_safe(p190, "表 11　各期建设内容与关注重点")

    # Update Table 11 cells in place (preserves tblGrid, tcW, borders, shading, cantSplit)
    t11 = doc.tables[10]
    t11_data = [
        ["建设阶段", "覆盖范围", "主要建设内容", "阶段目标与关注重点"],
        [
            "一期\n生产试点",
            "集团内适用 L1 隔离的一家区域公司、两个业务板块及下属场站",
            "两个门户共用一个域名，对接集团 IAM，开通两级租户及首批模式 A 共享应用；按表 9 配置 L1 隔离环境，实施双准入校验、三层权限校验、三层配额控制与独立审计。",
            "管理员能够顺利完成租户开通与授权，场站人员可正常办理首批共享业务；跨租户与跨场站越权访问受到拦截，超出配额的资源申请和调用受到限制，个别可选服务开通失败不影响已就绪且无前置依赖的服务运行，关键操作全程留痕可查。",
        ],
        [
            "二期\n分批推广",
            "更多区域公司、业务板块及 L1 租户",
            "扩大模式 A 共享应用接入范围，接入模式 B 常规独占应用和模式 C 既有独立系统；完善 Argo CD 配置纠偏、12 套配额模板与临时额度到期回收机制，提供成本分摊报表并开展故障隔离演练。",
            "常规增购和退订经审批后自动执行，配置偏差能够自动修正，临时额度到期后恢复原配额，各单位可依据原始用量复核分摊结果，单租户异常或超限不波及其他租户。",
        ],
        [
            "三期\n加强隔离",
            "按第五章确定为 L2 或 L3 的核心业务及 B 类外部合作方",
            "按隔离等级配置独占物理节点池、专用网关、独立数据库与中间件；需要独立集群时，按隔离要求选用虚拟集群或独立物理集群，完善跨档迁移、独立备份和故障恢复机制。",
            "计算、网络、数据与备份的隔离方式符合各租户的实际要求，跨档迁移或故障恢复后原有隔离措施持续有效，租户退出后能够完整回收相关资源。",
        ],
    ]
    for ri, row_vals in enumerate(t11_data):
        for ci, val in enumerate(row_vals):
            cell = t11.rows[ri].cells[ci]
            if "\n" in val:
                # Preserve clean single-para with soft line break <w:br/> inside cell
                p = cell.paragraphs[0]
                parts = val.split("\n")
                replace_para_text_safe(p, parts[0])
                r_el = p._p.findall(qn("w:r"))[0]
                for extra in parts[1:]:
                    br = OxmlElement("w:br")
                    t_el = OxmlElement("w:t")
                    t_el.text = extra
                    r_el.append(br)
                    r_el.append(t_el)
            else:
                replace_cell_text_safe(cell, val)
            # Keep Table 11 cells compact (1.03x line spacing) so Fig 6 + complete Table 11 share Page 32
            for cp in cell.paragraphs:
                ppr = cp._p.find(qn("w:pPr"))
                if ppr is not None:
                    sp = ppr.find(qn("w:spacing"))
                    if sp is not None:
                        sp.set(qn("w:line"), "240")
                        sp.set(qn("w:lineRule"), "auto")
                        sp.set(qn("w:before"), "20")
                        sp.set(qn("w:after"), "20")

    # Section 8(3) rewrite (4 paragraphs already exist: p192-p195)
    replace_para_text_safe(p191, "（三）试点验证与上线建议")
    p191.paragraph_format.page_break_before = True
    replace_para_text_safe(
        p192,
        "具体试点范围、验证方式及上线安排，由业务方和建设团队结合实际业务节奏确定。以下围绕实施过程中的主要风险点提出参考建议：",
    )
    replace_para_text_safe(
        p193,
        "1. 梳理现有条件与首批接入范围。实施前可先了解集团 IAM 身份联邦协议、现有容器集群版本、各业务板块数据库与中间件配置，以及待接入应用和数据平台、人工智能平台对外服务的交付方式、租户映射与计量能力，为确定首批试点应用和改造工作量提供参考。",
    )
    replace_para_text_safe(
        p194,
        "2. 结合原型与试点环境验证关键技术问题。可先借助演示原型走查单一域名路由、两级租户开通、权限切换、越权拦截、按需启动及审计校验等主要流程（原型中的模拟组件不替代生产环境验证）。进入实际环境后，重点关注两类技术问题：一是达梦 DM8 或金仓 V9 中行级安全策略在会话和事务中的作用范围，特别是连接池复用及请求异常结束后是否残留租户上下文；二是结合厂商技术资料和试点运行情况，核实国产缓存与消息中间件的租户隔离、高峰处理及故障恢复表现。",
    )
    replace_para_text_safe(
        p195,
        "3. 结合运行表现安排分批推广与系统变更。试点期间可结合实际场景观察统一入口切换、控制面短时不可用、单租户配额超限及单个应用异常对已开通业务的影响。后续推广可根据试点运行情况分批推进；涉及独占资源部署、隔离等级调整或数据迁移等重大变更时，按现行制度办理审批，并结合预计中断时间与恢复方式统筹安排实施窗口。",
    )

    # Tighten TOC 1 / TOC 2 style spacing slightly so all 33 TOC entries fit cleanly on Page 2
    for st_name, before, after, line in [
        ("toc 1", "36", "8", "264"),
        ("toc 2", "0", "0", "248"),
    ]:
        st_el = doc.styles[st_name]._element
        ppr = st_el.find(qn("w:pPr"))
        if ppr is None:
            ppr = OxmlElement("w:pPr")
            st_el.append(ppr)
        sp = ppr.find(qn("w:spacing"))
        if sp is None:
            sp = OxmlElement("w:spacing")
            ppr.append(sp)
        sp.set(qn("w:before"), before)
        sp.set(qn("w:after"), after)
        sp.set(qn("w:line"), line)
        sp.set(qn("w:lineRule"), "auto")

    tmp_save = os.path.join(SCRATCH, "work_r33_prezip.docx")
    doc.save(tmp_save)

    # Inject updated image4.png, new image6.png, and new relationship entry in _rels/document.xml.rels
    with zipfile.ZipFile(tmp_save, "r") as zin:
        rels_raw = zin.read("word/_rels/document.xml.rels")
        ET.register_namespace("", "http://schemas.openxmlformats.org/package/2006/relationships")
        rels_root = ET.fromstring(rels_raw)
        new_rel = ET.SubElement(
            rels_root,
            "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship",
            {
                "Id": new_rid,
                "Type": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
                "Target": "media/image6.png",
            },
        )
        new_rels_bytes = ET.tostring(rels_root, encoding="utf-8", xml_declaration=True)

        with zipfile.ZipFile(WORK_DOCX, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == "word/media/image4.png":
                    zout.writestr(item, fig4_bytes)
                elif item.filename == "word/_rels/document.xml.rels":
                    zout.writestr(item, new_rels_bytes)
                else:
                    zout.writestr(item, zin.read(item.filename))
            # Add brand new image6.png
            zout.writestr("word/media/image6.png", fig6_bytes)

    os.remove(tmp_save)

    # Sanity verify media MD5s immediately
    with zipfile.ZipFile(WORK_DOCX, "r") as z:
        for path, exp in EXPECTED_OLD_MD5.items():
            act = md5_hex(z.read(path))
            assert act == exp, f"{path} MD5 changed! {act} != {exp}"
        assert md5_hex(z.read("word/media/image4.png")) == md5_hex(fig4_bytes)
        assert md5_hex(z.read("word/media/image6.png")) == md5_hex(fig6_bytes)

    print("APPLY_R33_DOCX: PASS ->", WORK_DOCX)
    print(f"  image4 md5={md5_hex(fig4_bytes)[:12]} bytes={len(fig4_bytes)}")
    print(f"  image6 md5={md5_hex(fig6_bytes)[:12]} bytes={len(fig6_bytes)}")


if __name__ == "__main__":
    main()
