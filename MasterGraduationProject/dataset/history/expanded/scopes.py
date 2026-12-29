"""Opening observation lists. No later revision or result enters membership."""
import hashlib
import json
from pathlib import Path
import re
from unified.wiki import duckdb, DEFAULT_ROOT

HISTORY = Path(__file__).resolve().parents[1]
# Match only explicit English category targets, as encoded in opening source.
WIKI = {
    "all": (None, "观察清单全部页面", "the entire page watchlist"),
    "bot": ("^Articles_created_by_Qbugbot$", "期初标有 Qbugbot 创建分类的页面", "pages tagged as created by Qbugbot at opening"),
    "beetles": ("^Beetles_", "期初分类名以 Beetles_ 开头的页面", "pages with an opening category starting with Beetles_"),
    "people": ("^Living_people$", "期初标有 Living people 分类的页面", "pages in Living people at opening"),
    "football": ("(?i)football", "期初分类名含 football 的页面", "pages whose opening categories mention football"),
    "villages": ("^Villages_in_", "期初分类名以 Villages_in_ 开头的页面", "pages with an opening category starting with Villages_in_"),
    "screen": ("(?i)(^|_)(films?|television)(_|$)", "期初分类名含 film、films 或 television 词项的页面", "pages with film, films or television as an opening category term")
}

def checked(root, name):
    sources=json.loads((HISTORY/"business/catalog/catalog.json").read_bytes())["source_sha256"]
    file=Path(root)/name
    if hashlib.sha256(file.read_bytes()).hexdigest()!=sources[name]:
        raise ValueError("changed input "+name)
    return str(file)

def roster(root=DEFAULT_ROOT):
    pages=checked(root,"bizsource420/pages.parquet")
    tokens=checked(root,"bizsource420/tokens.parquet")
    with duckdb.connect(":memory:", config={"threads":1}) as db:
        ids=[r[0] for r in db.execute("SELECT page_id FROM read_parquet(?) ORDER BY page_id",[pages]).fetchall()]
        if len(ids)!=len(set(ids)) or len(ids)!=12596:
            raise ValueError("opening roster")
        categories=db.execute("""SELECT DISTINCT t.page_id,t.target FROM read_parquet(?) t
            JOIN read_parquet(?) p USING(page_id,rev)
            WHERE p.body='text_checked' AND t.kind='category'""",[tokens,pages]).fetchall()
    groups={"all":ids}
    for name,(regex,_,_) in WIKI.items():
        if regex:
            match=re.compile(regex).search
            groups[name]=sorted({page for page,label in categories if match(label)})
            if not groups[name]:
                raise ValueError("empty scope "+name)
    return groups

def wiki_groups(root=DEFAULT_ROOT):
    return {**roster(root), "all":None}
