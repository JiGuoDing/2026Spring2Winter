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
import sys
import tempfile
import time
from urllib.parse import quote, unquote

PREFIX = "<!-- handoff-v1 "
MARKER = "<!-- generated: session-handoff/v1"
SLUG = re.compile(r"[\w-]{1,64}")
FIELDS = {"id", "task", "title", "event", "kind", "status", "summary",
          "parents", "sources", "delta", "state", "next"}
PARTS = {"delta": "本次增量", "state": "截至本阶段的任务状态", "next": "下一步与验收"}
KINDS = {"live": "当次", "backfill": "补录", "revision": "修订"}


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


def local_source(root, ref, warn_missing=False):
    require(not re.search(r"[\x00-\x1f\\]", ref), f"路径格式错误 {ref}")
    if ref.startswith(("https://", "http://")):
        return None
    require(not ref.startswith("/") and ":" not in ref and ".." not in ref.split("/"),
            f"来源必须相对项目根目录 {ref}")
    p = safe(root, root / ref)
    if not p.exists() and warn_missing:
        print(f"警告：旧记录缺少依据 {ref}，请用 check 核对", file=sys.stderr)
    else:
        require(p.exists(), f"缺少依据 {ref}")
    return p


def validate(root, row, warn_missing=False):
    require(isinstance(row, dict), "记录必须是 JSON 对象")
    missing = FIELDS - row.keys()
    extra = row.keys() - FIELDS - {"recorded", "historical", "session"}
    require(not missing and not extra, f"缺失 {missing} 多余 {extra}")
    for k in row.keys() - {"parents", "sources", "historical"}:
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
            local_source(root, ref, warn_missing)
        else:
            require(ref[8:].strip(), "缺少会话证据说明")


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
    # Known timestamps order independent branches. An explicit predecessor
    # always comes first, even when its successor only has day precision.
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


def read_rows(root, base, warn_missing=False):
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
                for field, label in PARTS.items():
                    marker = "\n## " + label + "\n"
                    require(body.count(marker) == 1, f"{path} 缺少或重复 {label}")
                    row[field] = body.split(marker)[1].split("\n## ")[0].strip()
                require("recorded" in row, f"{path} 缺记录时间")
                validate(root, row, warn_missing)
                key = row["id"]
                require(key not in rows, f"重复标识 {key}")
                require(path == base / filename(row), f"记录路径不匹配 {path}")
                rows[key] = row
                for link in re.findall(r"\]\(([^)\n]+)\)", body):
                    if link.startswith(("https://", "http://", "#")):
                        continue
                    # The derived index may be missing while it is being rebuilt.
                    if link == "../../README.md":
                        continue
                    dest = unquote(link.split("#")[0])
                    require(not Path(dest).anchor and ":" not in dest, f"非相对链接 {link}")
                    file = (path.parent / dest).resolve()
                    require(file.is_relative_to(root), f"本地链接越界 {link}")
                    if not file.exists() and warn_missing and not file.is_relative_to(folder):
                        print(f"警告：旧链接缺失 {key} {link}", file=sys.stderr)
                    else:
                        require(file.exists(), f"本地链接失效 {link}")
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
    lines = ["# 项目交接", "",
             f"**{len(groups)} 条任务线 · {len(items)} 份记录**　[时间线](#时间线) · [按任务查阅](#按任务查阅)", "",
             "时间线从近到远，明确的前序优先。同日缺少时刻时不推断跨任务顺序。补录时间见各记录。"
             "分叉需核对，历史状态和授权不自动延续。", "", "## 任务概况", "",
             "| 任务 | 状态 | 任务进度 | 摘要 |", "|---|---|---|---|"]
    for task, group in groups.items():
        heads = tips(group)
        for r in heads or group[:1]:
            flag = ("仅历史" if not heads else "分叉待核对" if len(heads) > 1 else r["status"])
            lines.append(f'| {task} | {flag} | {table_link(r)} | {r["summary"]} |')
    lines += ["", "## 时间线", "", "| 事件 | 任务 | 里程碑 | 来源 |", "|---|---|---|---|"]
    for r in items:
        lines.append(f'| {r["event"]} | {r["task"]} | {table_link(r)} | {KINDS[r["kind"]]} |')
    lines += ["", "## 按任务查阅"]
    for task, group in groups.items():
        lines += ["", "### " + task, ""]
        for r in group:
            lines.append(f'- {r["event"]}　{table_link(r)} · {r["status"]}')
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


def prepare(root, base, incoming, warn_missing=False):
    rows = read_rows(root, base, warn_missing)
    check_graph(rows)
    fresh = []
    seen = set()
    for row in incoming:
        validate(root, row)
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
    fresh = set(fresh)
    return rows, [k for k in order if k in fresh]


def update(root, base, command, incoming):
    path = safe(root, base / "README.md")
    old = path.read_text(encoding="utf-8-sig") if path.exists() else None
    rows, fresh = prepare(root, base, incoming, warn_missing=command != "check")
    new = index_text(rows)
    if command == "check":
        require(old == new, "索引缺失、过期或被修改")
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
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    require(root.is_dir(), "项目目录不存在")
    base = safe(root, root / "handoffs")
    require(bool(args.input) == (args.command in ("add", "preview")), "检查 --input")
    data = []
    if args.input:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        data = data if isinstance(data, list) else [data]
        require(data, "空批次")
    if args.command in ("preview", "check"):
        update(root, base, args.command, data)
    else:
        base.mkdir(exist_ok=True)
        with lock(base):
            update(root, base, args.command, data)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError) as exc:
        sys.exit(f"handoff: {exc}")
