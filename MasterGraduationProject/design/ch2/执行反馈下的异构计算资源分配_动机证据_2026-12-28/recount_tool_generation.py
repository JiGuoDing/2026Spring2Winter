import csv,json,math,sys,hashlib,re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'资源池总量与会话份额_动机证据_2026-12-28'))
from recount_ch1 import FORMAL,read_event
from check_turn_visibility import observe

def main():
    """读取正式自主执行的按需局部重执行收据，区分逻辑调用与实查。只输出 CSV。"""
    digest = {name:sha for sha,name in (l.split("  ",1) for l in
              (FORMAL/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines() if l)}
    for name in ['evidence/receipts.zip','tables/tasks.csv','evidence/source.zip']:
        assert hashlib.sha256((FORMAL/name).read_bytes()).hexdigest() == digest[name]
    with (FORMAL/'tables/tasks.csv').open(encoding='utf-8-sig') as f:
        tasks=[r for r in csv.DictReader(f) if r['phase']=='autonomous']
    assert len(tasks)==18*4*4
    labels={code:title for title,code in re.findall(
        r'^\| ([^|\n]+?) (E\d\d) \|',(FORMAL/'events.md').read_text(encoding='utf-8-sig'),re.M)}
    accepted={code for code in labels if all(r['dual']=='True' for r in tasks if r['event']==code)}
    assert len(accepted)==13
    budget=2496  # 见第一章推理服务日志核对.json 与远端正式日志第 11 行
    rows=[]
    with ZipFile(FORMAL/'evidence/receipts.zip') as archive:
        for row in tasks:
            if row['arm']!='DARP':
                continue
            code=row['event']
            repeat=int(row['round'])
            t=read_event(archive,code,repeat)
            turns=t['timing']['inference']
            assert len(turns)==int(row['model_turns'])
            for k,n,calls,*_ in observe(t,row):
                m=turns[k-1]
                p=m['prompt']
                assert m['cached_tokens']==0
                rows.append([labels[code], code,repeat,k,int(code in accepted),p,m['generated'],
                             n,len(calls),m['latency_ms'],math.ceil(p/budget),
                             math.ceil(p/(budget-3))])
    assert len(rows)==140 and sum(r[4] for r in rows)==92
    assert all(v==4 for v in Counter((r[1],r[3]) for r in rows).values())
    sys.stdout.reconfigure(encoding='utf-8')
    out=csv.writer(sys.stdout,lineterminator='\n')
    out.writerow(['事件','归档事件','重复','模型轮次','四组四轮共同通过','输入词元','输出词元','逻辑调用数',
                  '后端实查数','整次模型请求客户端毫秒','理想输入分块下界_2496','假设另三条普通解码均占1_2493'])
    out.writerows(sorted(rows,key=lambda r:r[1:4]))

if __name__=='__main__':
    main()
