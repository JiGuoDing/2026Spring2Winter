"""Append Markdown milestones, validate their graph and rebuild the derived index."""
import argparse
import contextlib
from datetime import date, datetime, timezone
import hashlib
import heapq
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, unquote

PREFIX = "<!-- handoff-v1 "
MARKER = "<!-- generated: session-handoff/v1"
SLUG = re.compile(r"[\w-]{1,64}")
HEX64 = re.compile(r"[0-9a-fA-F]{64}")
MACHINE_PATH_RE = re.compile(r"(?:[A-Za-z]:\\Users\\[^\\\s`\"')]+|/Users/[^/\s`\"')]+|/home/[^/\s`\"')]+)")
FIELDS = {"id", "task", "title", "event", "kind", "status", "summary",
          "parents", "sources", "delta", "state", "next"}
OPTIONAL = {"recorded", "historical", "session", "open_items", "resolved_items", "artifacts", "roles"}
PARTS = {"delta": "本次增量", "state": "截至本阶段的任务状态", "next": "下一步与验收"}
KINDS = {"live": "当次", "backfill": "补录", "revision": "修订"}
OPEN_STATUSES = {"open", "deferred", "superseded"}
ACTIVE_OPEN_STATUSES = {"open", "deferred"}
ARTIFACT_ROLES = {"deliverable", "snapshot", "repro-script", "report"}
MUTABILITIES = {"mutable", "immutable"}
ROLE_KEYS = ("author", "executor", "reviewer", "verification")
ROLE_KEY_SET = set(ROLE_KEYS)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def safe(root, path):
    """Refuse traversal, existing directory links and Windows reparse points."""
    p = root
    for part in path.relative_to(root).parts:
        require(part not in ("..", ".") and ":" not in part, f"越界路径 {path}")
        p /= part
        require(not p.is_symlink() and not getattr(p, "is_junction", lambda: False)(),
                f"链接目录或文件 {p}")
    require(path.resolve().is_relative_to(root), f"越界路径 {path}")
    return path


def moment(event):
    if event == "unknown":
        return ""
    if len(event) == 10:
        return date.fromisoformat(event).isoformat()
    dt = datetime.fromisoformat(event.replace("Z", "+00:00"))
    require(dt.tzinfo is not None, "精确时间须含 UTC 偏移")
    return dt.astimezone(timezone.utc).isoformat()


def filename(row):
    day = row["event"][:10]
    stem = re.sub(r"[^\w-]+", "-", row["title"]).strip("-")[:24] or "record"
    return Path("records", day[:7] if day != "unknown" else day,
                f'{day}_{row["task"][:18]}_{stem}_{row["id"]}.md')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_rel_path(root, ref):
    require(isinstance(ref, str) and ref.strip(), "路径不能为空")
    require(not re.search(r"[\x00-\x1f\\]", ref), f"路径格式错误 {ref}")
    require(not ref.startswith("/") and ":" not in ref and ".." not in ref.split("/"),
            f"路径必须相对项目根目录 {ref}")
    return safe(root, root / ref)


def load_migrations(root, base):
    """Load optional handoffs/migrations.json mapping old archived paths to new ones."""
    mpath = safe(root, base / "migrations.json")
    if not mpath.exists():
        return {}
    data = json.loads(mpath.read_text(encoding="utf-8-sig"))
    require(isinstance(data, list), "migrations.json 必须是 JSON 数组")
    mapping = {}
    for entry in data:
        require(isinstance(entry, dict), "migrations.json 条目必须是对象")
        req = {"from", "to"}
        allowed = {"from", "to", "sha256", "moved_at", "by_record"}
        require(req <= entry.keys() and entry.keys() <= allowed,
                f"migrations.json 条目字段错误 {sorted(entry.keys())}")
        src, dst = entry["from"], entry["to"]
        check_rel_path(root, src)
        check_rel_path(root, dst)
        require(src != dst, f"migrations.json 起点与终点相同 {src}")
        require(src not in mapping, f"migrations.json 重复映射 {src}")
        if "sha256" in entry:
            require(isinstance(entry["sha256"], str) and HEX64.fullmatch(entry["sha256"]),
                    f"migrations.json 无效 sha256 {src}")
        for opt in ("moved_at", "by_record"):
            if opt in entry:
                require(isinstance(entry[opt], str) and entry[opt].strip(),
                        f"migrations.json 无效 {opt}")
        mapping[src] = entry
    # Cycle check across full mapping
    for start in mapping:
        seen = set()
        cur = start
        while cur in mapping:
            require(cur not in seen, f"migrations.json 存在循环映射 {cur}")
            seen.add(cur)
            cur = mapping[cur]["to"]
    return mapping


def resolve_local(root, migrations, ref):
    """Resolve ref relative to root, following migrations.json if moved."""
    direct = check_rel_path(root, ref)
    if direct.exists():
        return direct, ref, None
    cur = ref
    seen = set()
    last_entry = None
    for _ in range(16):
        if cur not in migrations:
            break
        require(cur not in seen, f"migrations.json 存在循环映射 {cur}")
        seen.add(cur)
        last_entry = migrations[cur]
        cur = last_entry["to"]
        cand = check_rel_path(root, cur)
        if cand.exists():
            return cand, cur, last_entry
    return direct, ref, last_entry


def local_source(root, ref, warn_missing=False, migrations=None):
    require(not re.search(r"[\x00-\x1f\\]", ref), f"路径格式错误 {ref}")
    if ref.startswith(("https://", "http://")):
        return None
    require(not ref.startswith("/") and ":" not in ref and ".." not in ref.split("/"),
            f"来源必须相对项目根目录 {ref}")
    p, _, _ = resolve_local(root, migrations or {}, ref)
    # Derived index may be absent during rebuild.
    if ref == "handoffs/README.md" and warn_missing:
        return p
    if not p.exists() and warn_missing:
        print(f"警告：旧记录缺少依据 {ref}，请用 check 核对", file=sys.stderr)
    else:
        require(p.exists(), f"缺少依据 {ref}")
    return p


def _check_single_line_text(val, label):
    require(isinstance(val, str) and val.strip() and "-->" not in val, f"无效字段 {label}")
    require("\n" not in val and "\r" not in val and "|" not in val, f"字段须单行 {label}")
    require(not re.search(r"[\[\]<>]", val), f"元数据使用纯文本 {label}")


def validate_optional_structures(root, row, warn_missing=False, migrations=None):
    open_ids = set()
    if "open_items" in row:
        items = row["open_items"]
        require(isinstance(items, list), "open_items 必须是数组")
        for it in items:
            require(isinstance(it, dict), "open_items 条目必须是对象")
            req = {"id", "summary", "status", "blocking"}
            allowed = req | {"owner", "trigger"}
            require(req <= it.keys() and it.keys() <= allowed,
                    f"open_items 条目字段错误 {sorted(it.keys())}")
            require(isinstance(it["id"], str) and SLUG.fullmatch(it["id"]), f"无效 open_items.id {it['id']}")
            require(it["id"] not in open_ids, f"重复 open_items.id {it['id']}")
            open_ids.add(it["id"])
            _check_single_line_text(it["summary"], f"open_items[{it['id']}].summary")
            require(it["status"] in OPEN_STATUSES, f"无效 open_items.status {it['status']}")
            require(isinstance(it["blocking"], bool), f"open_items[{it['id']}].blocking 必须为布尔值")
            for opt in ("owner", "trigger"):
                if opt in it:
                    _check_single_line_text(it[opt], f"open_items[{it['id']}].{opt}")

    res_ids = set()
    if "resolved_items" in row:
        items = row["resolved_items"]
        require(isinstance(items, list), "resolved_items 必须是数组")
        for it in items:
            require(isinstance(it, dict), "resolved_items 条目必须是对象")
            req = {"id", "resolution", "evidence"}
            require(it.keys() == req, f"resolved_items 条目字段错误 {sorted(it.keys())}")
            require(isinstance(it["id"], str) and SLUG.fullmatch(it["id"]), f"无效 resolved_items.id {it['id']}")
            require(it["id"] not in res_ids, f"重复 resolved_items.id {it['id']}")
            res_ids.add(it["id"])
            _check_single_line_text(it["resolution"], f"resolved_items[{it['id']}].resolution")
            _check_single_line_text(it["evidence"], f"resolved_items[{it['id']}].evidence")

    overlap = open_ids & res_ids
    require(not overlap, f"同一记录的 open_items 与 resolved_items 冲突 {sorted(overlap)}")

    if "artifacts" in row:
        items = row["artifacts"]
        require(isinstance(items, list), "artifacts 必须是数组")
        seen_paths = set()
        for it in items:
            require(isinstance(it, dict), "artifacts 条目必须是对象")
            req = {"path", "role", "mutability"}
            allowed = req | {"size", "sha256"}
            require(req <= it.keys() and it.keys() <= allowed,
                    f"artifacts 条目字段错误 {sorted(it.keys())}")
            ap = it["path"]
            require(isinstance(ap, str) and ap.strip() and not re.search(r"[\r\n<>\[\]]", ap),
                    f"无效 artifacts.path {ap}")
            require(ap not in seen_paths, f"重复 artifacts.path {ap}")
            seen_paths.add(ap)
            require(it["role"] in ARTIFACT_ROLES, f"无效 artifacts.role {it['role']}")
            require(it["mutability"] in MUTABILITIES, f"无效 artifacts.mutability {it['mutability']}")
            if "size" in it:
                require(type(it["size"]) is int and it["size"] >= 0, f"无效 artifacts.size {ap}")
            if "sha256" in it:
                require(isinstance(it["sha256"], str) and HEX64.fullmatch(it["sha256"]),
                        f"无效 artifacts.sha256 {ap}")
            local_source(root, ap, warn_missing, migrations)

    if "roles" in row:
        roles = row["roles"]
        require(isinstance(roles, dict) and bool(roles), "roles 必须是非空对象")
        require(roles.keys() <= ROLE_KEY_SET, f"roles 含未知键 {sorted(roles.keys() - ROLE_KEY_SET)}")
        for k, v in roles.items():
            _check_single_line_text(v, f"roles.{k}")


def validate(root, row, warn_missing=False, migrations=None):
    require(isinstance(row, dict), "记录必须是 JSON 对象")
    missing = FIELDS - row.keys()
    extra = row.keys() - FIELDS - OPTIONAL
    require(not missing and not extra, f"缺失 {missing} 多余 {extra}")
    scalar_skip = {"parents", "sources", "historical", "open_items", "resolved_items", "artifacts", "roles"}
    for k in row.keys() - scalar_skip:
        v = row[k]
        require(isinstance(v, str) and v.strip() and "-->" not in v, f"无效字段 {k}")
        if k not in PARTS:
            require("\n" not in v and "\r" not in v and "|" not in v, f"字段须单行 {k}")
            require(not re.search(r"[\[\]<>]", v), f"元数据使用纯文本 {k}")
    for k in ("id", "task"):
        require(SLUG.fullmatch(row[k]), f"无效 {k}")
    require(row["kind"] in KINDS, "无效 kind")
    require(isinstance(row.get("historical", False), bool), "historical 必须为布尔值")
    require(re.fullmatch(r"unknown|\d{4}-\d\d-\d\d(?:T.+)?", row["event"]), "无效事件时间")
    moment(row["event"])
    if "recorded" in row:
        require(datetime.fromisoformat(row["recorded"]).tzinfo is not None, "缺少记录时区")
    for k in ("parents", "sources"):
        values = row[k]
        require(isinstance(values, list) and all(isinstance(x, str) and x.strip() for x in values)
                and len(values) == len(set(values)), f"无效或重复 {k}")
    require(row["sources"], "须有证据")
    require(row["kind"] != "revision" or row["parents"], "修订须指向原记录")
    for ref in row["sources"]:
        require(not re.search(r"[\r\n<>\[\]]", ref), "来源须为单行路径、网址或会话标识")
        if not ref.startswith("session:"):
            local_source(root, ref, warn_missing, migrations)
        else:
            require(ref[8:].strip(), "缺少会话证据说明")
    validate_optional_structures(root, row, warn_missing, migrations)


def check_graph(rows):
    children = {key: [] for key in rows}
    counts = {}
    for key, row in rows.items():
        counts[key] = len(row["parents"])
        for parent in row["parents"]:
            require(parent in rows, f"{key} 缺少前序 {parent}")
            require(rows[parent]["task"] == row["task"], f"{key} 跨任务前序")
            require(row.get("historical") or not rows[parent].get("historical"),
                    f"{key} 的前序仅供追溯，请改用同任务的有效前序")
            children[parent].append(key)
    queue = [(moment(rows[k]["event"]), k) for k, n in counts.items() if not n]
    heapq.heapify(queue)
    order = []
    while queue:
        _, key = heapq.heappop(queue)
        order.append(key)
        for child in children[key]:
            counts[child] -= 1
            if not counts[child]:
                heapq.heappush(queue, (moment(rows[child]["event"]), child))
    require(len(order) == len(rows), "存在循环前序")
    return order


def check_open_items_inheritance(rows, incoming_ids=None, allow_drop=False):
    """Ensure active open_items from direct parents are either carried forward or resolved."""
    incoming_ids = set(incoming_ids or ())
    for key, row in rows.items():
        if not row["parents"]:
            continue
        parent_open = {
            it["id"]
            for p in row["parents"]
            if not rows[p].get("historical")
            for it in rows[p].get("open_items", [])
            if it["status"] in ACTIVE_OPEN_STATUSES
        }
        if not parent_open:
            continue
        handled = (
            {it["id"] for it in row.get("open_items", [])}
            | {it["id"] for it in row.get("resolved_items", [])}
        )
        dropped = sorted(parent_open - handled)
        if not dropped:
            continue
        msg = f"{key} 遗漏前序未决事项 {', '.join(dropped)}；请承接至 open_items、在 resolved_items 关闭，或传 --allow-drop"
        if key in incoming_ids and not allow_drop:
            raise ValueError(msg)
        print(f"警告：{msg}", file=sys.stderr)


def fill_artifact_hashes(root, row, migrations):
    for art in row.get("artifacts", []):
        p, _, _ = resolve_local(root, migrations, art["path"])
        if p.exists() and p.is_file():
            art.setdefault("size", p.stat().st_size)
            art.setdefault("sha256", sha256_file(p))


def check_evidence(root, base, rows, migrations):
    """Layer 2: verify immutable artifacts, active-tip mutable artifacts, and migration hashes."""
    active_tips = set()
    groups = {}
    for r in rows.values():
        groups.setdefault(r["task"], []).append(r)
    for group in groups.values():
        for r in tips(group):
            active_tips.add(r["id"])

    checked = 0
    for key, row in rows.items():
        for art in row.get("artifacts", []):
            is_tip = key in active_tips
            if art["mutability"] == "mutable" and not is_tip:
                continue
            p, resolved_ref, _ = resolve_local(root, migrations, art["path"])
            require(p.exists() and p.is_file(), f"证据缺失 {key} {art['path']} (解析为 {resolved_ref})")
            if "size" in art:
                actual_size = p.stat().st_size
                require(actual_size == art["size"],
                        f"证据大小不符 {key} {art['path']}：预期 {art['size']}，实际 {actual_size}")
            if "sha256" in art:
                actual_sha = sha256_file(p)
                require(actual_sha.lower() == art["sha256"].lower(),
                        f"证据哈希不符 {key} {art['path']}：预期 {art['sha256'][:12]}，实际 {actual_sha[:12]}")
            checked += 1

    for src, entry in migrations.items():
        if "sha256" not in entry:
            continue
        p, _, _ = resolve_local(root, migrations, src)
        require(p.exists() and p.is_file(), f"迁移目标缺失 {src} -> {entry['to']}")
        actual_sha = sha256_file(p)
        require(actual_sha.lower() == entry["sha256"].lower(),
                f"迁移哈希不符 {src} -> {entry['to']}：预期 {entry['sha256'][:12]}，实际 {actual_sha[:12]}")
        checked += 1

    print(f"evidence  已校验 {checked} 项证据/迁移")


def _run_git(cwd, args):
    try:
        r = subprocess.run(
            ["git", "-c", "core.quotepath=false", "-C", str(cwd), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
        )
        return r.returncode, r.stdout, r.stderr
    except (OSError, subprocess.SubprocessError):
        return -1, "", ""


def check_portable(root, base, rows, migrations):
    """Layer 3: check Git tracking, .gitignore collisions, dirty state, and machine-local refs."""
    groups = {}
    for r in rows.values():
        groups.setdefault(r["task"], []).append(r)
    active_tip_rows = [r for group in groups.values() for r in tips(group)]
    active_refs = set()
    for r in active_tip_rows:
        for ref in r["sources"]:
            if not ref.startswith(("session:", "http://", "https://")):
                active_refs.add(ref)
        for art in r.get("artifacts", []):
            active_refs.add(art["path"])

    rc, out, _ = _run_git(root, ["rev-parse", "--show-toplevel"])
    git_root = Path(out.strip()).resolve() if rc == 0 and out.strip() else None

    issues = []
    warnings = []
    if git_root is None:
        warnings.append("未检测到 Git 仓库或 git 命令不可用，跳过跟踪状态检查")
    else:
        rc_t, out_t, _ = _run_git(git_root, ["ls-files"])
        tracked = set(out_t.splitlines()) if rc_t == 0 else set()
        rc_s, out_s, _ = _run_git(git_root, ["status", "--porcelain", "-uall"])
        dirty = {}
        if rc_s == 0:
            for line in out_s.splitlines():
                if len(line) >= 4:
                    dirty[line[3:].strip().strip('"')] = line[:2]
        for ref in sorted(active_refs):
            p, resolved_ref, _ = resolve_local(root, migrations, ref)
            try:
                rel_git = p.resolve().relative_to(git_root).as_posix()
            except ValueError:
                issues.append(f"越出 Git 根：{ref}")
                continue
            rc_ig, _, _ = _run_git(git_root, ["check-ignore", "-q", rel_git])
            if rc_ig == 0:
                issues.append(f"被 .gitignore 忽略：{resolved_ref}")
            elif rel_git not in tracked:
                issues.append(f"未入 Git 索引：{resolved_ref}")
            elif rel_git in dirty:
                issues.append(f"有未提交修改({dirty[rel_git].strip()})：{resolved_ref}")

    for r in active_tip_rows:
        blob = "\n".join(r.get(f, "") for f in PARTS)
        m_paths = sorted(set(MACHINE_PATH_RE.findall(blob)))
        if m_paths:
            warnings.append(f"{r['id']} 正文含本机绝对路径：{', '.join(m_paths[:3])}")
        if ".tmp/" in blob or ".tmp\\" in blob:
            warnings.append(f"{r['id']} 正文引用 .tmp/ 临时目录")

    for w in warnings:
        print(f"portable 警告：{w}", file=sys.stderr)
    if issues:
        detail = "\n  - ".join(issues[:20])
        suffix = f"\n  ...（共 {len(issues)} 项）" if len(issues) > 20 else ""
        raise ValueError(f"portable 发现 {len(issues)} 项不可迁移依赖：\n  - {detail}{suffix}")
    print(f"portable  活跃末端引用 {len(active_refs)} 项全部已跟踪且干净（警告 {len(warnings)}）")


def _strip_optional_sections(body):
    """Strip generated optional sections before splitting standard PARTS."""
    for marker in ("\n## 产出与快照\n", "\n## 未决与已关闭事项\n"):
        if marker in body:
            body = body.split(marker, 1)[0]
    return body


def read_rows(root, base, warn_missing=False, migrations=None):
    migrations = migrations if migrations is not None else {}
    rows = {}
    folder = safe(root, base / "records")
    if folder.exists():
        for here, dirs, files in os.walk(folder, onerror=raise_os_error):
            for d in dirs:
                safe(root, Path(here, d))
            for name in files:
                if not name.endswith(".md"):
                    continue
                path = safe(root, Path(here, name))
                content = path.read_text(encoding="utf-8-sig")
                header, _, body = content.partition("\n")
                require(header.startswith(PREFIX) and header.endswith(" -->"), f"记录头损坏 {path}")
                row = json.loads(header[len(PREFIX):-4])
                require(isinstance(row, dict), f"记录头类型错误 {path}")
                core_body = _strip_optional_sections(body)
                for field, label in PARTS.items():
                    marker = "\n## " + label + "\n"
                    require(core_body.count(marker) == 1, f"{path} 缺少或重复 {label}")
                    row[field] = core_body.split(marker)[1].split("\n## ")[0].strip()
                require("recorded" in row, f"{path} 缺记录时间")
                validate(root, row, warn_missing, migrations)
                key = row["id"]
                require(key not in rows, f"重复标识 {key}")
                require(path == base / filename(row), f"记录路径不匹配 {path}")
                rows[key] = row
                for link in re.findall(r"\]\(([^)\n]+)\)", body):
                    if link.startswith(("https://", "http://", "#")):
                        continue
                    if link == "../../README.md":
                        continue
                    dest = unquote(link.split("#")[0])
                    require(not Path(dest).anchor and ":" not in dest, f"非相对链接 {link}")
                    file = (path.parent / dest).resolve()
                    require(file.is_relative_to(root), f"本地链接越界 {link}")
                    if not file.exists():
                        rel_from_root = file.relative_to(root).as_posix()
                        resolved_file, _, mig = resolve_local(root, migrations, rel_from_root)
                        if mig is not None and resolved_file.exists():
                            continue
                        if warn_missing and not file.is_relative_to(folder):
                            print(f"警告：旧链接缺失 {key} {link}", file=sys.stderr)
                        else:
                            require(False, f"本地链接失效 {link}")
    return rows


def raise_os_error(error):
    raise error


def relative(start, end):
    return encode(Path(os.path.relpath(end, start)).as_posix())


def encode(path):
    return "".join(c if c.isalnum() else quote(c, safe="/_.-") for c in path)


def render(root, base, row, rows):
    meta = {k: v for k, v in row.items() if k not in PARTS}
    head = json.dumps(meta, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    folder = (base / filename(row)).parent
    links = [f'[{rows[k]["title"]}]({relative(folder, base / filename(rows[k]))})'
             for k in row["parents"]]
    tag = KINDS[row["kind"]] + (" · 仅供历史追溯" if row.get("historical") else "")
    lines = [PREFIX + head + " -->", f'# {row["title"]}', "",
             f'**{row["task"]}** · {row["status"]} · {tag} · [返回索引](../../README.md)', "",
             f'事件 {row["event"]}　记录 {row["recorded"]}', "", row["summary"]]
    if links:
        lines += ["", "前序　" + " · ".join(links)]
    if row.get("session"):
        lines += ["", "来源　" + row["session"]]
    if row.get("roles"):
        role_parts = [f"{k}: {row['roles'][k]}" for k in ROLE_KEYS if k in row["roles"]]
        lines += ["", "角色　" + " · ".join(role_parts)]
    for field, label in PARTS.items():
        lines.extend(["", "## " + label, "", row[field]])
    lines.extend(["", "## 依据", ""])
    for ref in row["sources"]:
        if ref.startswith("session:"):
            lines.append("- 会话证据　" + ref[8:])
        elif ref.startswith(("http://", "https://")):
            lines.append(f"- <{ref}>")
        else:
            dest = relative(folder, root / ref)
            lines.append(f"- [{Path(ref).name}]({dest})")
    if row.get("artifacts"):
        lines.extend(["", "## 产出与快照", "",
                      "| 路径 | 角色 | 可变性 | 大小 | SHA256 |",
                      "|---|---|---|---|---|"])
        for art in row["artifacts"]:
            dest = relative(folder, root / art["path"])
            sz = str(art["size"]) if "size" in art else "-"
            sh = art["sha256"][:12] if "sha256" in art else "-"
            lines.append(f'| [{Path(art["path"]).name}]({dest}) | {art["role"]} | {art["mutability"]} | {sz} | {sh} |')
    if row.get("open_items") or row.get("resolved_items"):
        lines.extend(["", "## 未决与已关闭事项", ""])
        if row.get("open_items"):
            lines.extend(["### 未决事项", ""])
            for it in row["open_items"]:
                blk = "阻塞" if it["blocking"] else "非阻塞"
                extra = []
                if it.get("owner"):
                    extra.append(f"责任方：{it['owner']}")
                if it.get("trigger"):
                    extra.append(f"触发：{it['trigger']}")
                tail = f"（{'；'.join(extra)}）" if extra else ""
                lines.append(f'- `{it["id"]}` [{it["status"]} · {blk}] {it["summary"]}{tail}')
        if row.get("resolved_items"):
            if row.get("open_items"):
                lines.append("")
            lines.extend(["### 本轮关闭", ""])
            for it in row["resolved_items"]:
                lines.append(f'- `{it["id"]}` {it["resolution"]}（依据：{it["evidence"]}）')
    return "\n".join(lines) + "\n"


def tips(items):
    active = [r for r in items if not r.get("historical")]
    prior = {p for r in active for p in r["parents"]}
    return [r for r in active if r["id"] not in prior]


def table_link(r):
    return f'[{r["title"]}]({encode(filename(r).as_posix())})'


def index_text(rows):
    items = [rows[k] for k in reversed(check_graph(rows))]
    groups = {}
    for r in items:
        groups.setdefault(r["task"], []).append(r)

    # Only add open-items column/section when active tips actually carry open/deferred items,
    # keeping legacy indexes 100% byte-for-byte identical.
    open_summary = []
    for task, group in groups.items():
        for r in tips(group):
            for it in r.get("open_items", []):
                if it["status"] in ACTIVE_OPEN_STATUSES:
                    open_summary.append((task, r, it))
    has_open = bool(open_summary)

    lines = ["# 项目交接", "",
             f"**{len(groups)} 条任务线 · {len(items)} 份记录**　[时间线](#时间线) · [按任务查阅](#按任务查阅)", "",
             "时间线从近到远，明确的前序优先。同日缺少时刻时不推断跨任务顺序。补录时间见各记录。"
             "分叉需核对，历史状态和授权不自动延续。", "", "## 任务概况", ""]
    if has_open:
        lines += ["| 任务 | 状态 | 未决 | 任务进度 | 摘要 |", "|---|---|---|---|---|"]
    else:
        lines += ["| 任务 | 状态 | 任务进度 | 摘要 |", "|---|---|---|---|"]
    for task, group in groups.items():
        heads = tips(group)
        for r in heads or group[:1]:
            flag = ("仅历史" if not heads else "分叉待核对" if len(heads) > 1 else r["status"])
            if has_open:
                active_it = [it for it in r.get("open_items", []) if it["status"] in ACTIVE_OPEN_STATUSES]
                blk_n = sum(1 for it in active_it if it["blocking"])
                cell = f"{len(active_it)}（阻塞 {blk_n}）" if blk_n else str(len(active_it))
                lines.append(f'| {task} | {flag} | {cell} | {table_link(r)} | {r["summary"]} |')
            else:
                lines.append(f'| {task} | {flag} | {table_link(r)} | {r["summary"]} |')
    lines += ["", "## 时间线", "", "| 事件 | 任务 | 里程碑 | 来源 |", "|---|---|---|---|"]
    for r in items:
        lines.append(f'| {r["event"]} | {r["task"]} | {table_link(r)} | {KINDS[r["kind"]]} |')
    lines += ["", "## 按任务查阅"]
    for task, group in groups.items():
        lines += ["", "### " + task, ""]
        for r in group:
            lines.append(f'- {r["event"]}　{table_link(r)} · {r["status"]}')
    if has_open:
        lines += ["", "## 未决事项汇总", "",
                  "| 任务 | 编号 | 状态 | 阻塞 | 说明 | 来源记录 |",
                  "|---|---|---|---|---|---|"]
        for task, r, it in open_summary:
            blk = "是" if it["blocking"] else "否"
            lines.append(f'| {task} | `{it["id"]}` | {it["status"]} | {blk} | {it["summary"]} | {table_link(r)} |')
    body = "\n".join(lines) + "\n"
    return f"{MARKER} {digest(body)} -->\n" + body


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


@contextlib.contextmanager
def lock(base):
    guard = base / ".writing"
    deadline = time.monotonic() + 20
    while True:
        try:
            guard.mkdir()
            break
        except FileExistsError:
            if time.monotonic() > deadline:
                raise ValueError(f"写入锁繁忙，检查是否有未结束的写入 {guard}")
            time.sleep(.05)
    try:
        yield
    finally:
        guard.rmdir()


def publish(path, text, *, replace=False):
    with tempfile.NamedTemporaryFile("w", encoding="utf8", newline="\n",
                                     dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    try:
        if replace:
            os.replace(temp, path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def prepare(root, base, incoming, warn_missing=False, allow_drop=False, fill_hashes=False):
    migrations = load_migrations(root, base)
    rows = read_rows(root, base, warn_missing, migrations)
    check_graph(rows)
    fresh = []
    seen = set()
    for row in incoming:
        if fill_hashes and isinstance(row, dict):
            fill_artifact_hashes(root, row, migrations)
        validate(root, row, warn_missing=False, migrations=migrations)
        require("recorded" not in row, "记录时间由脚本生成")
        key = row["id"]
        require(key not in seen, f"批内重复 {key}")
        seen.add(key)
        for field in PARTS:
            row[field] = row[field].strip().replace("\r\n", "\n")
            require(not re.search(r"^## |]\(", row[field], re.M),
                    "正文可用三级标题，引用放在 sources")
        if key in rows:
            require(row == {k: v for k, v in rows[key].items() if k != "recorded"},
                    f"{key} 内容冲突，请新增修订记录")
            continue
        row["recorded"] = datetime.now().astimezone().isoformat(timespec="seconds")
        fresh.append(key)
        rows[key] = row
    order = check_graph(rows)
    fresh_set = set(fresh)
    check_open_items_inheritance(rows, incoming_ids=fresh_set, allow_drop=allow_drop)
    return rows, [k for k in order if k in fresh_set], migrations


def update(root, base, command, incoming, *, allow_drop=False, fill_hashes=False,
           evidence=False, portable=False):
    path = safe(root, base / "README.md")
    old = path.read_text(encoding="utf-8-sig") if path.exists() else None
    rows, fresh, migrations = prepare(
        root, base, incoming,
        warn_missing=command != "check",
        allow_drop=allow_drop,
        fill_hashes=fill_hashes,
    )
    new = index_text(rows)
    if command == "check":
        require(old == new, "索引缺失、过期或被修改")
        if evidence:
            check_evidence(root, base, rows, migrations)
        if portable:
            check_portable(root, base, rows, migrations)
    elif command != "preview":
        if old is not None and old != new:
            header, _, body = old.partition("\n")
            if header != f"{MARKER} {digest(body)} -->":
                require(command == "rebuild" and header.startswith(MARKER + " "),
                        "索引有人工作改动或非自动生成，已保留。请核对后再重建")
                backup = safe(root, base / ("README." + digest(old)[:16] + ".bak"))
                if not backup.exists():
                    publish(backup, old)
                require(backup.read_text(encoding="utf8") == old, "索引备份冲突")
                print(f"已保留原索引 {backup}")
        for key in fresh:
            row = rows[key]
            target = safe(root, base / filename(row))
            target.parent.mkdir(parents=True, exist_ok=True)
            publish(target, render(root, base, row, rows))
        if new != old:
            require(old is None or path.read_text(encoding="utf-8-sig") == old, "索引写入冲突，请复核")
            publish(path, new, replace=old is not None)
    print(f"{command}  新增 {len(fresh)}  共 {len(rows)}  {path}")
    for key in fresh:
        print(filename(rows[key]).as_posix())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["preview", "add", "check", "rebuild"])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--input", type=Path, help="UTF-8 JSON object or list for preview/add")
    parser.add_argument("--allow-drop", action="store_true",
                        help="Warn instead of failing when open_items from parents are dropped")
    parser.add_argument("--fill-hashes", action="store_true",
                        help="Populate missing size/sha256 on incoming artifacts")
    parser.add_argument("--evidence", action="store_true",
                        help="Verify artifact/migration sizes and SHA-256 hashes (check only)")
    parser.add_argument("--portable", action="store_true",
                        help="Check Git tracking, .gitignore collisions, and machine-local refs (check only)")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    require(root.is_dir(), "项目目录不存在")
    base = safe(root, root / "handoffs")
    require(bool(args.input) == (args.command in ("add", "preview")), "检查 --input")
    require(not (args.evidence or args.portable) or args.command == "check",
            "--evidence/--portable 仅用于 check")
    require(not (args.allow_drop or args.fill_hashes) or args.command in ("add", "preview"),
            "--allow-drop/--fill-hashes 仅用于 preview/add")
    data = []
    if args.input:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        data = data if isinstance(data, list) else [data]
        require(data, "空批次")
    opts = dict(allow_drop=args.allow_drop, fill_hashes=args.fill_hashes,
                evidence=args.evidence, portable=args.portable)
    if args.command in ("preview", "check"):
        update(root, base, args.command, data, **opts)
    else:
        base.mkdir(exist_ok=True)
        with lock(base):
            update(root, base, args.command, data, **opts)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError) as exc:
        sys.exit(f"handoff: {exc}")
