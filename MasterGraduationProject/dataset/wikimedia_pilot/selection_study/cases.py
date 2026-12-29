"""Freeze paired cases before inference. The first four scope conditions form a 2x2."""
from pathlib import Path
import sys,json,random,hashlib,re,itertools
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from trial import MENU,question,at
ROOT=Path(__file__).resolve().parent
PILOT=ROOT.parent
tool_names=['titles','edits','markers','one','private','screen','scope']
alias=['count_distinct_titles','list_revised_pages','inspect_three_pages','inspect_page_12','inspect_page_75901582','filter_revised_pages','summarize_all_pages']
desc=[
'Count distinct titles, not texts. Returns a single number.',
'All pages revised in the window. Return IDs, titles and revision frequencies, with no threshold filter.',
'Only the three fixed IDs 12, 305 and 75901582. Return per-page revision IDs and marker counts, never totals.',
'Only page 12. Return revision ID and marker count.',
'Only page 75901582. Return revision ID and marker count.',
'Start with revised pages only. Return two lists (at most nine markers and unknown) plus revised total.',
'Start with all eligible pages, even if unchanged. Return four totals: readable, missing, readable with at most nine markers, and the revised subset of that last group.'
]
head,tail=MENU.split('titles =')[0],'\nReturn ONLY the single tool name.'
orig=re.split(r'(?<=\.)[ \n](?=[a-z]+ = )',MENU[len(head):-len(tail)])
assert [v.split(' = ')[0] for v in orig]==tool_names
def render(mode):
    names=alias if mode in ['rename','both'] else tool_names
    lines=[n+' = '+(desc[i] if mode in ['describe','both'] else orig[i].split(' = ')[1]) for i,n in enumerate(names)]
    order=list(range(7));between=[' ','\n','\n',' ','\n','\n']
    if mode=='lines':between=['\n']*6
    if mode.startswith('rotate'):
        k=int(mode[-1]);order=order[k:]+order[:k]
    if mode.startswith('drop_'):order.remove(tool_names.index(mode[5:]))
    if mode=='swap':order[5],order[6]=order[6],order[5]
    if mode=='neutral':lines=['choice_'+chr(97+i)+' = '+s.split(' = ')[1] for i,s in enumerate(orig)]
    if mode=='schema':
        forms=['scalar','rows','rows','rows','rows','two lists and a count','four counts']
        lines=[json.dumps(dict(name=n,output=forms[i],description=desc[i]),separators=(',',':')) for i,n in enumerate(names)]
        between=['\n']*6
    return head+''.join(('' if not i else between[i-1])+lines[j] for i,j in enumerate(order))+tail
assert render('original')==MENU
scopes=[
("I need a citation coverage report for our entire collection. How many pages have readable source text and how many lack it? Of the readable ones, how many have at most nine references? How many of that last group were revised in the window?",
"我想了解整个文章库的引注覆盖情况。多少页能读取正文，多少页不能？可读页面中有多少页的引注至多九处？其中有多少页在窗口内被修订过？"),
("Give me four page counts. (1) Source available. (2) Source unavailable. (3) Source available and no more than nine reference tags. (4) Pages in (3) with an edit in the period.",
"请依次统计四项页数。①可读正文。②未能读取正文。③可读且引注数不超过九处。④第三项中在本时段有过编辑的页面。"),
("Before looking at edit activity, count pages with and without verifiable text, then count readable pages having nine or fewer markers. Finally tell me how many in that last count saw an edit during the period.",
"先不考虑编辑活动，统计正文能核验和不能核验的页数，再统计可核验且标记不超过九处的页数。最后看后一类中有多少在本时段内被编辑过。"),
("Prepare a dashboard row for the whole collection: readable pages | pages without text evidence | readable pages with <=9 markers | pages from the previous column revised within the window.",
"请为整个文章库填写一行看板数据：正文可读页数、缺少正文证据的页数、可读且引注不超过九处的页数、前一列中在统计期内有修订的页数。"),
("An editor needs totals, not a list. Across the collection, give the numbers with accessible source, without accessible source, and with accessible source containing at most nine citations. Of the last group, how many changed in this period?",
"编辑需要汇总数，不需要名单。统计全部页面中正文可读取、正文不可读取、正文可读取且引注不超过九处的页数。最后一组里有多少在这段时间有修订？"),
("For all eligible pages, count sources we can check and sources we cannot. Narrow the checkable set to pages with at most nine reference tags. Report its size and the number of its members edited during this interval.",
"面向全部符合条件的页面，先数一数能核验和不能核验正文的各有多少。把能核验的范围缩到引注不超过九处，报告这个集合的大小及其中本时段发生过编辑的页数。"),
("I'm auditing our pages, including inactive ones. Return totals for available text, missing text, and available text with up to nine markers. Within the third category also count pages revised in this time range.",
"我在盘点文章，包括不活跃的页面。请统计有正文、缺正文、正文可读且标记至多九处这三项页数，再统计第三项中在当前时间范围内发生过修订的页数。"),
("For our quality review, break the whole inventory into two counts by text availability. Start with available, then unavailable. Also report the count of readable pages with at most nine citations and how many of them have edits during the period.",
"为了评估质量，请按正文有无分两项统计所有页面，先报可读页数，再报缺失页数。另外给出可读且引注不超过九处的页数及其中这段时间被编辑过的页数。")]
controls={
'edits':[
("Which pages were revised during the period? Give one row per ID with its current title and number of revisions.","哪些页面在统计期内被修订？每个页号一行，列出当前标题和修订次数。"),
("Show every edited page once, with page ID, title at the snapshot and edit frequency in this interval.","请列出所有被编辑过的页面，按页去重，提供页号、快照标题及该时段编辑频次。"),
("Prepare an activity register for this time range. Include all revised page IDs, snapshot titles and counts of changes per page.","请做一份这段时间的活动清单，列出所有修订过的页号、当前标题和各页修订次数。")],
'screen':[
("Among pages revised during the period, list those with at most nine markers. List unknowns separately and give the total number of revised pages.","对这段时间内修订过的页面，列出标记至多九处的名单，另列未知名单，并报告修订页总数。"),
("Audit only edited pages. Give one list for up to nine references, one for unavailable text, and the size of the entire edited set.","只检查发生过编辑的页面。引注至多九处和正文缺失各列一份清单，同时给出所有已编辑页面总数。"),
("Start with pages changed in this window. Supply the complete count of those pages and two tables: nine or fewer citations and missing source.","以本时段改过的页面为范围。报告其总页数，另附两张表，分别列出引注不超过九处和正文缺失的页面。")]}
def wording(t,l,start,w):
    en=l=='en';idx=0 if en else 1
    old=question(start,l,t)
    if w=='base':return old
    split='unknown. ' if en else '缺文记未知。'
    prefix,suffix=old.split(split);prefix+=split
    if w in ('universe','output','contract'):
        a=(' Include never-edited pages in the first three counts.' if en else '前三项包含从未编辑过的页面。')
        b=(' Output a JSON array of four integers only. No table or named fields.' if en else '只输出由四个整数构成的JSON数组，不附表，不添加字段名。')
        return old+(a if w!='output' else '')+(b if w!='universe' else '')
    if w=='no_refs':
        return prefix.split('Count <ref>' if en else '引注计ref')[0]+suffix
    if w=='term':return prefix+suffix.replace('markers','reference tags')
    if w=='goal_first':return suffix+'\n'+prefix.rstrip()
    if w=='explicit':return prefix+suffix.replace('ALL such pages','ALL eligible pages, including pages without edits in the window').replace('全部这些页面','全部符合条件的页面（包括窗口内没有编辑的页面）')
    return prefix+(scopes if t=='scope' else controls[t])[int(w[1:])][idx]
def freeze():
    cases=[]
    main=['original','lines','rename','describe','both','schema','swap','neutral']
    def add(t,l,start,w,mode,group):
        msg=wording(t,l,start,w)+render(mode)
        cases.append(dict(id=len(cases),task=t,lang=l,start=start,form=w,menu=mode,group=group,prompt=msg))
    for l,start in itertools.product(['en','zh'],[0,180]):
        for t in ('scope','edits','screen'):
            forms=['base']+(['universe','output','contract','explicit'] if t=='scope' else [])
            forms+=['p'+str(i) for i in range(8 if t=='scope' else 3)]
            for w in forms:
                for mode in main:add(t,l,start,w,mode,'matrix')
            for j in range(1,7):add(t,l,start,'base','rotate'+str(j),'order')
            for w in ['goal_first']+(['no_refs'] if t=='edits' else [])+(['term'] if t=='scope' and l=='en' else []):
                add(t,l,start,w,'original','probe')
        for w in ('base','contract'):
            for drop in ('screen','markers','titles','edits'):add('scope',l,start,w,'drop_'+drop,'remove')
        for t in ('scope','edits','screen'):
            for i in range(4):add(t,l,start,'base','original','repeat')
    for name,folder,w in [('results','paired2','base'),('contract','paired2_contract','contract')]:
        hashes=json.loads((PILOT/name/'summary.json').read_text())['code']
        assert all(hashlib.sha256((PILOT/f).read_bytes()).hexdigest()==hashes[f] for f in ['trial.py','worker.py','service.py'])
        for start in [0,180]:
            old=json.loads((PILOT/'private/lab2'/folder/f'trace{start}.json').read_text(encoding='utf8'))
            for r in old:
                if r['task']=='scope':assert wording('scope',r['lang'],start,w)==r['question']
    with open(ROOT/'cases.jsonl','x',encoding='utf8') as f:
        for c in cases:f.write(json.dumps(c,ensure_ascii=False)+'\n')
    print('cases',len(cases),len(set(c['prompt'] for c in cases)),hashlib.sha256((ROOT/'cases.jsonl').read_bytes()).hexdigest())
if __name__=='__main__':freeze()
