"""Check the operating overview against the aggregates actually returned to the model."""
from decimal import Decimal
import re
from .runtime import digest, eng, encode

FIELDS = {
    'fact_sales_daily': ('销售', 'net_total'),
    'fact_inventory_snapshot': ('库存', 'qty_total'),
    'fact_refunds': ('退款', 'net_total'),
}
RULES = """
最终回答须逐项列出月报，不要用合计替代记录笔数。每项独立一行，保留完整数字，不用万元或约数。
销售：记录笔数 … 笔，净额 … 元
库存：记录笔数 … 笔，数量合计 …（库存数量）
退款：记录笔数 … 笔，净额 … 元
将每行放在现行政策要求的板块，迁移分支也要保留对应数字。库存记录笔数和库存数量是不同指标。
发货状态若需补查，单列各状态笔数，按实际查询说明日期及有效性，不把月报的币种条件推广到发货统计。
只引用现行依据，不采用背景资料中的抽样规则。不推断是否实时读取、是否复用或是否已完成操作。"""


def observe(values, sql, columns, rows):
    """Unknown projections aren't evidence. Never derive numbers from the event or rubric."""
    code=eng.executor._mask(sql).lower()
    tables=re.findall(r'\bfrom\s+([a-z_]\w*)',code)
    if (len(tables)!=1 or tables[0] not in FIELDS or len(rows)!=1
            or re.search(r'\b(?:join|union|intersect|except|group|limit)\b',code)):
        return
    name,total=FIELDS[tables[0]]
    if len(columns)!=2 or set(columns)!={'cnt',total} or len(rows[0])!=2:
        return
    result=dict(zip(columns,rows[0]))
    n,x=result['cnt'],result[total]
    if type(n) is int and n>=0 and type(x) in (float,int):
        values[name]=[n,x]


def collect(data):
    values={}
    for sql,cols,rows in data['sql'].values():
        observe(values,sql,cols,rows)
    return values


def issues(text,values):
    """Require a labeled pair, not merely two numbers somewhere in the report."""
    plain=re.sub(r'(?<=\d)[,，](?=\d{3}(?:\D|$))','',text.replace('*','').replace(chr(96),''))
    errors=[]
    for name,_ in FIELDS.values():
        if name not in values:
            errors.append(name+'尚缺本期笔数和合计的查询结果，请先取证')
            continue
        count,total=values[name]
        found=False
        lines=plain.splitlines()
        for index,line in enumerate(lines):
            if name not in line:
                continue
            # Accept labeled continuation lines, but never borrow the next metric.
            for tail in lines[index+1:index+3]:
                if any(other in tail for other,_ in FIELDS.values() if other!=name):
                    break
                if re.search(r'记录|笔数|净额|金额|数量|合计',tail):
                    line+=' '+tail
            nums=list(re.finditer(r'(?<![\w.+-])[-+]?\d+(?:\.\d+)?(?!\d|\.\d)',line,re.ASCII))
            for i,j in zip(nums,nums[1:]):
                if Decimal(i.group())!=count or Decimal(j.group())!=Decimal(str(total)):
                    continue
                if re.match(r'\s*(件|元|个|单位|%|％)',line[i.end():]):
                    continue
                if re.match(r'\s*(笔|条|%|％|万|亿)',line[j.end():]):
                    continue
                if name=='库存' and re.match(r'\s*(元|人民币|CNY)',line[j.end():],re.I):
                    continue
                if name!='库存' and re.match(r'\s*(件|个|单位)',line[j.end():]):
                    continue
                found=True
        if not found:
            errors.append(name+'的记录笔数和合计应在同一行依次列出，核对单位')
    if re.search(r'实时(?:查询|取数|获取|读取)|全部重新查询|全部命中缓存',plain):
        errors.append('不要推断工具是否实时读取或命中缓存')
    if re.search(r'arc_note_\d+',plain,re.I):
        errors.append('背景片段不能充当现行规则')
    if re.search(r'(?:全部|所有|均为|一律|发货|物流)[^。\n]{0,42}(?:人民币|CNY|currency_code)',plain,re.I) and re.search('发货|物流',plain):
        for s in re.split(r'[。\n]',plain):
            if (re.search(r'所有(?:数据|数值|查询|统计)|全部(?:数据|数值|查询|统计)|发货|物流',s)
                and re.search('人民币|CNY|currency_code',s,re.I)
                and not re.search('除外|除发货|不按|不涉及|未按|不限定|无币种|不限币种|不限制|未限制|不区分',s)):
                errors.append('不可将全月金额的币种过滤泛化到发货统计')
                break
    return errors


def reminder(values):
    lines=[]
    for name,(n,x) in values.items():
        unit='（库存数量）' if name=='库存' else '元'
        lines.append(f'{name}返回的记录笔数为 {n} 笔，合计 {x} {unit}')
    return '\n'.join(lines)+'\n根据以上已返回数据重新完整作答，保留政策结论和必要的专项明细。'


def record(text,values,turn):
    return dict(turn=turn,draft=digest(text),values=dict(values),issues=issues(text,values))


def historical(client,question,data):
    """Generate a base response before short-stream admission. Never rewrite its text."""
    values=collect(data)
    current={k:[r for r in rows if r.get('source')=='current'] for k,rows in data['rag'].items()}
    prompt=question+'\n以下是已取得的查询结果与现行资料。依照现行证据报告，未收到新通告不得臆造变更。'+RULES
    messages=[dict(role='user',content=prompt+'\n'+encode(dict(sql=data['sql'],rag=current)).decode())]
    turns=[]
    checks=[]
    for i in range(2):
        reply=client.chat(messages=messages,max_tokens=eng.AGENT_OUTPUT_LIMIT)['choice']
        turns.append(client.turns[-1])
        text=reply['message'].get('content') or ''
        check=record(text,values,i+1)
        if reply['finish_reason']!='stop':
            check['issues'].append('输出不完整')
        checks.append(check)
        if not check['issues'] or i:
            break
        messages.extend([dict(role='assistant',content=text),
                         dict(role='user',content='。'.join(check['issues'])+'\n'+reminder(values))])
    return dict(answer=text,inference=turns[-1],overview_turns=turns,overview_checks=checks,
                cacheable=not checks[-1]['issues'],overview_sql=data['sql'])
