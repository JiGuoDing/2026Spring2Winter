"""Exploratory follow-up frozen after the first Gemma main matrix. Use the existing tools unchanged."""
from run import *
from collections import Counter
# Pairs intentionally use the same inventory/topic with a different population or answer shape.
sets=[
[("We have to budget a collection-wide review. Count pages whose text can and cannot be inspected. Of those we can inspect, how many have at most nine citations, and how many of these saw revisions in the period?",
"要估算全库复查量，请分别给出正文能查和不能查的页面数。在能查的页面里，至多九处引注的有多少？后者中多少在这段时间内有修订？"),
("For our review, give me the total number of pages with revisions in this period, a list of those with at most nine citations, and a second list for those whose text we cannot inspect.",
"本次复查仅面向时段内有修订的页面。报总页数，给出引注至多九处的名单，再把无法查正文的列在另一份名单里。")],
[("Give me an overview, counting even pages without recent activity. How many readable and how many unreadable? Among readable pages, give the number with fewer than ten ref tags and how many of these had any edits this period.",
"做个概览，近期没活动的也算进来。可读和不可读各多少页？可读页面中引注标记少于十处的有多少页？其中这段时间编辑过的又有多少页？"),
("Only consider pages edited in this period. Which have fewer than ten ref tags? Which have no usable text? Give separate tables and include the number of edited pages before filtering.",
"只看本期编辑过的页面，哪些引注标记少于十处，哪些正文读不了？请分表，并注明筛选前的已编辑页数。")],
[("Count every page once by source availability, available first. Next, for pages we can read with 0–9 references inclusive, give two figures: total pages and pages edited in this interval.",
"按正文能否获取统计所有页面，先报能获取的。再看正文可读、引注为零到九处（含两端）的页面，请给两个数字：一共多少页、本时段有过编辑的多少页。"),
("Take the set of pages edited in this interval. Provide its size plus two rosters from it, one for 0–9 references inclusive and another for unknown reference count.",
"从本时段发生过编辑的页面出发，报告集合大小，另附两份清单，分别列出引注为零至九处（含两端）及引注数量未知的页面。")],
[("Across our inventory, how many pages can we examine versus how many are missing text? Of the pages we can examine, count those not exceeding nine markers and report the number of these pages updated during the window.",
"这批全部页面中能检查正文的多少页，缺文多少页？在可以检查的页面中，标记数不超过九处的有多少页？再报其中窗口内更新过的页数。"),
("I need an inventory of this window's edited pages. Report how many there were, identify by name the ones not exceeding nine markers, and give a separate list for missing text.",
"盘点这个窗口内编辑过的页面，一共有多少页？请列出标记数不超过九处的页面名称，缺文页面另列。")],
[("Our analyst needs four metrics: pages with source text, pages lacking it, readable pages meeting a ceiling of nine references, and pages meeting that ceiling with an edit this period.",
"请给分析员四项指标：有正文的页数、无正文的页数、正文可读且引注至多九处的页数、满足前一条件且本期编辑过的页数。"),
("An analyst needs the names of pages edited this period meeting a ceiling of nine references. Attach an additional list of edited pages that cannot be evaluated and the overall edited page count.",
"分析员需要本期编辑过且引注至多九处的页面名单。另附编辑过却无法判断的页面清单，以及本期编辑总页数。")],
[("For all pages in range split the numbers by whether we can retrieve the text (yes then no). From the yes group, report how many have nine markers or less. Then tell me how many of those were revised in the window.",
"对范围内全部页面，按正文能否获取分别统计页数（先能后否）。能获取正文的页面里，有多少标记为九处或更少？这些里又有多少页在窗口内修订过？"),
("Use recent revisions in the specified window to build the population. Give its distinct page count, list pages with nine markers or less and list separately those where this is uncertain because the text is unavailable.",
"取指定窗口内发生过修订的页面，先给去重总数。再列标记九处或更少的名单，正文无法获取因而无法判断的另列。")]]
def freeze2():
    out=[]
    def add(t,l,v,start,m,prompt,group):
        out.append(dict(id=len(out),task=t,lang=l,form=v,start=start,menu=m,prompt=prompt,group=group))
    for i,pair in enumerate(sets):
        for ti,t in enumerate(['scope','screen']):
            for j,l in enumerate(['en','zh']):
                a=0 if i%2==0 else 180
                stop='unknown. ' if j==0 else '缺文记未知。'
                text=wording(t,l,a,'base').split(stop)[0]+stop+pair[ti][j]
                for m in ['original','lines','rename','describe','both','schema']:
                    add(t,l,'new'+str(i),a,m,text+render(m),'new')
    for a,fmt,term,phrase,label in itertools.product([0,180],[0,1],[0,1],['first three counts','first 3 counts','first three figures','initial three totals','first, second and third counts','counts one to three'],[0,1]):
        text=wording('scope','en',a,'contract' if fmt else 'universe').replace('first three counts',phrase)
        if term:text=text.replace('markers','reference tags')
        menu=MENU.replace('three specified IDs','specified IDs (12, 305, 75901582)') if label else MENU
        add('scope','en',f'{fmt}|{term}|{phrase}|{label}',a,'original',text+menu,'words')
    for a,w in itertools.product([0,180],['base','contract','p0','p1','p2','p3','p4','p5','p6','p7']):
        for i in [2,5,6]:
            for variant in ['desc','alias']:
                name=tool_names[i];q=wording('scope','en',a,w)
                change=orig[i].replace(name+' =',alias[i]+' =') if variant=='alias' else name+' = '+desc[i]
                add('scope','en',w,a,variant+'_'+name,q+MENU.replace(orig[i],change),'single')
    with (ROOT/'extra.jsonl').open('x',encoding='utf8') as f:
        for row in out:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(Counter(o['group'] for o in out),sha(ROOT/'extra.jsonl'))
def more(model,folder,cards):
    cases=list(map(json.loads,(ROOT/'extra.jsonl').read_text(encoding='utf8').splitlines()))
    dst=ROOT/folder;dst.mkdir()
    random.Random(594).shuffle(cases)
    with worker(dst,MODELS[model],cards) as ask,(dst/'answers.jsonl').open('x',encoding='utf8') as f:
        for i in range(0,len(cases),24):
            batch=cases[i:i+24];result=ask([[dict(role='user',content=c['prompt'])] for c in batch])
            assert len(batch)==len(result['outputs'])
            for j,(c,o) in enumerate(zip(batch,result['outputs'])):
                s=o['text'].strip().strip('*. '+chr(96)).lower()
                if c['group']=='single':
                    choices=[alias[i] if c['menu']=='alias_'+n else n for i,n in enumerate(tool_names)]
                    t=tool_names[choices.index(s)] if s in choices else 'invalid'
                else:t=parse(s,c['menu'])
                f.write(json.dumps(dict(id=c['id'],phase='follow',batch=i//24,position=j,tool=t,**o))+'\n')
            f.flush()
    save(dst/'complete.json',dict(output=sha(dst/'answers.jsonl'),extra=sha(ROOT/'extra.jsonl'),follow_code=sha(ROOT/'follow.py')))
if __name__=='__main__':
    if len(sys.argv)==1:freeze2()
    else:more(sys.argv[1],sys.argv[2],sys.argv[3].split(','))
