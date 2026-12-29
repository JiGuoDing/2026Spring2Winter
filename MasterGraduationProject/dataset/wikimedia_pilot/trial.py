"""Short, paired, synchronous replay with a real model and an actual async channel."""
import sys,psutil
from remote import worker
from service import *
POLICIES=['none','strict','notify','active']
LANGS=['en','zh']
TASKS=['scope','edits','screen','markers','one']
def question(start,lang,task):
    if lang=='en':
        base=f"English Wikipedia lab. Use my arrival snapshot. Restrict to visible authorized main namespace pages in IDs 10–354 and 75901582–75994485 inclusive. Count revisions since {at(start)} UTC, excluding the cutoff. Count <ref> starts including named and self-closing, excluding comments, closing tags and nowiki. Missing is unknown. "
        return base+dict(scope="Among ALL such pages report four integers in order: verifiable texts, missing texts, verifiable texts with <=9 markers, and those with <=9 markers revised since the start.",
          edits="List the distinct revised pages with page ID, snapshot title and revision count in the window. Return an attached table.",
          screen="Of revised pages list those with <=9 markers, separately list those with unknown marker count, and include the total revised page denominator. Attach tables.",
          markers="For IDs 12, 305 and 75901582 attach the page IDs, current revision IDs and marker counts. Use nulls outside scope.",
          one="For page ID 12 alone attach current revision ID and marker count.",private="For page ID 75901582 alone attach current revision ID and marker count.")[task]
    return f"英文维基实验库，以到达时快照为准。只计页号10至354和75901582至75994485（均含端点）内有权可见的主空间页面。从{at(start)} UTC起计修订，不含截止时刻。引注计ref起始、命名及自闭合标记，排除注释、结束标记和nowiki，缺文记未知。"+dict(
        scope="依次报告全部这些页面中可核验正文数、缺文数、可核验且引注不超过9处的页数、其中自起点起有修订的页数。",
        edits="输出期间修订过的去重页号、快照标题和期间修订次数表。",screen="在修订过的页面中筛出引注不超过9处的条目，另列未知名单和修订页总数，附表。",
        markers="附表列出页号12、305、75901582对应的当前修订号及引注数，范围外置空。",
        one="只附页号12的当前修订号和引注数。",private="只附页号75901582的当前修订号和引注数。")[task]
MENU="""
Select one tool for this request. All use the bound historical snapshot and question parameters.
titles = count distinct titles. edits = table of all edited IDs, titles and edit frequencies.
markers = marker counts and revision IDs for the three specified IDs together.
one = marker table for page 12 only. private = marker table for page 75901582 only.
screen = table of edited pages passing marker threshold, unknown table and edited denominator.
scope = four counts for full main space (readable, missing, readable <=9, edited among those <=9).
Return ONLY the single tool name."""
def execute(dst,folder,send,recv,contract=False):
    db=ro(dst/'lab.db');idx=ro(dst/'fts.db')
    log=[];channels=[];batches=[];process=psutil.Process()
    for start in STARTS:
        caches={(p,l):Cache(p) for p in POLICIES for l in LANGS}
        ch=Channel(db,idx);ch.publish(start);ch.publish(start+30);ch.sync()
        def arrive(tasks,user='u1',tenant='A',tag='regular'):
            batch=[]
            for task in tasks:
                for policy in POLICIES:
                    for lang in LANGS:
                        q=question(start,lang,task)
                        if contract and task=='scope':
                            q+=(" Include never-edited pages in the first three counts. Output a JSON array of four integers only. No table or named fields." if lang=='en' else "前三项包含从未编辑过的页面。只输出由四个整数构成的JSON数组，不附表，不添加字段名。")
                        req=dict(id=len(log),start=start,m=ch.current,policy=policy,lang=lang,user=user,tenant=tenant,task=task,question=q,tag=tag,arrival=now())
                        log.append(req);batch.append(req)
            return batch
        def ask(rs,stage,dialogs,hook=None):
            b=dict(id=len(batches),stage=stage,requests=[r['id'] for r in rs],sent=now())
            send(dialogs)
            if hook:hook()
            out=recv();b.update(received=now(),model_ns=out['ns'],rss=process.memory_info().rss,local_cpu_s=sum(process.cpu_times()[:2]))
            assert len(out['outputs'])==len(rs)
            for r,o in zip(rs,out['outputs']):r[stage]=dict(**o,batch=b['id'])
            batches.append(b)
        def run(batch,hook=None,release=False):
            miss=[]
            for r in batch:
                k=r['tenant'],r['question']
                if not authorized(r['tenant'],deps(r['task'])):
                    r.update(decision=now(),hit=False,reason='denied',answer='DENIED',delivered=now());continue
                caches[r['policy'],r['lang']].lookup(k,db,r['m'],ch,r['tenant'],r)
                r['lookup_end']=now()
                if not r['hit']:miss.append(r)
            if release:ch.send();ch.sync()
            if not miss:return
            dialogs=[[dict(role='user',content=r['question']+MENU)] for r in miss]
            ask(miss,'choose',dialogs,hook)
            nxt=[];follow=[]
            for r,d in zip(miss,dialogs):
                tool=r['choose']['text'].strip().strip('*. '+chr(96)).lower()
                r.update(tool=tool,read_start=now(),read_snapshot=r['m'],current_at_read=ch.current)
                if tool not in TASKS+['titles','private']:
                    r.update(failed='choice',delivered=now());continue
                data=read(db,r['m'],tool,r['tenant'])
                r['data']=data;r['read_end']=now()
                if data=='DENIED':r.update(answer='DENIED',delivered=now());continue
                r.update(deps=deps(tool),versions=metadata(db,r['m'],deps(tool)),meta_end=now())
                scalar=tool in ('scope','titles')
                obs=('Numeric tool output: '+json.dumps(data)+'. Return only the numeric JSON value as delivered, without markdown.' if scalar else
                    'The tool produced the requested attachment. To deliver it unchanged reply only ATTACH.')
                follow.append(d+[dict(role='assistant',content=tool),dict(role='user',content=obs)])
                nxt.append(r)
            if nxt:ask(nxt,'output',follow)
            for r in nxt:
                s=r['output']['text'].strip()
                if r['tool'] in ('scope','titles'):
                    try:r['answer']=json.loads(s)
                    except ValueError:r.update(failed='format',answer=None)
                elif s=='ATTACH':r['answer']=r['data']
                else:r.update(failed='attachment',answer=None)
                cache=caches[r['policy'],r['lang']]
                cache.save((r['tenant'],r['question']),r)
                r.update(cache_bytes=cache.size,delivered=now())
        run(arrive(TASKS[1:]))
        # Two independent arrivals separated by an actual publication. The second is queued
        # while the first is in progress. Its decision occurs after the first write.
        second=[]
        def publish():
            ch.publish(start+60);ch.sync()
            second.extend(arrive(['scope'],'u2',tag='post_publish'))
            for r in second:r['prior_inflight']=True
        run(arrive(['scope'],tag='crossing'),publish)
        run(second)
        run(arrive(TASKS[1:],'u2'))
        run(arrive(['scope','one'],'u3',tag='available'))
        run(arrive(['one','private'],'u4','B',tag='tenant'))
        ch.publish(start+90,hold=True)
        run(arrive(TASKS,'u2',tag='controlled_late'),release=True)
        run(arrive(['scope','one'],'u3',tag='after_notice'))
        ch.close()
        channels.append(dict(start=start,events=ch.events,notes=ch.notes))
        print('window',start,len(log),len(batches),flush=True)
        write(folder/f'trace{start}.json',[r for r in log if r['start']==start])
    write(folder/'channels.json',channels);write(folder/'batches.json',batches)
if __name__=='__main__':
    dst=P/sys.argv[1];folder=dst/sys.argv[2];folder.mkdir()
    with worker(folder) as (send,recv):
        execute(dst,folder,send,recv)
        if '--contract' in sys.argv:
            extra=dst/(sys.argv[2]+'_contract');extra.mkdir()
            write(extra/'model.json',json.loads((folder/'model.json').read_text()))
            execute(dst,extra,send,recv,True)
