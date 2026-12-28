"""Read-only descriptive counts for the June 6-7 UTC partitions, no content or IDs exported.
Source: Azure/AzurePublicDataset, GitHubCopilotCodingAgentDataset2026.md (CC BY).
Liu et al., Agentic Coding in the Wild, arXiv:2608.00101.
Run with Python 3.10+ and requests. Archives are processed one at a time in memory.
"""
from collections import Counter
import gzip, hashlib, io, json, tarfile, requests, time

URL = 'https://github.com/Azure/AzurePublicDataset/releases/download/ghcp-coding-agent-2026/'
FILES = {
    '2026-06-06': (124247983,'9546e3fd156d379e2420b8a0ada496ff507cf74aab32b9fc97bd1b6b353fa182'),
    '2026-06-07': (139262550,'8b6da125b486aea3eb37c752adf6be14d61dd1e6a584f5967bca7077fafe8c3c'),
}

def get_archive(day):
    size, expected = FILES[day]
    url = URL + 'date.' + day + '.tar.gz'
    data = io.BytesIO()
    for start in range(0, size, 8*1024*1024):
        end = min(size, start + 8*1024*1024)-1
        for trial in range(4):
            try:
                with requests.get(url,headers={'Range': f'bytes={start}-{end}'},timeout=(12,55),stream=True) as r:
                    r.raise_for_status()
                    if r.status_code==200 and int(r.headers.get('Content-Length',0))==size:
                        data = io.BytesIO(r.content)
                        data.seek(0,2)
                    else:
                        assert r.status_code==206 and r.headers['Content-Range']==f'bytes {start}-{end}/{size}',(r.status_code,r.headers.get('Content-Range'))
                        chunk=r.content
                        assert len(chunk)==end-start+1
                        data.write(chunk)
                break
            except (requests.RequestException, AssertionError) as exc:
                if trial==3:
                    raise RuntimeError((day,start, type(exc).__name__, getattr(getattr(exc,'response',None),'status_code',None))) from None
                time.sleep(1+trial)
        if data.tell()==size:
            break
    assert data.tell()==size and hashlib.sha256(data.getbuffer()).hexdigest()==expected
    data.seek(0)
    return data

def observe(record,t):
    t['sessions']+=1
    session_many=False
    for turn in record['turns']:
        t['user_turns']+=1
        batches=turn.get('tool_batches') or []
        t['llm_calls']+=len(turn.get('llm_calls') or [])
        if not batches:
            continue
        t['turns_with_batches']+=1
        widths=[len(b.get('function_calls') or []) for b in batches]
        t['batches']+=len(widths)
        t['calls']+=sum(widths)
        for w in widths:
            t['batches_'+(str(w) if w<5 else '5plus')]+=1
        t['turns_2plus_batches']+=int(len(widths)>1)
        session_many |= max(widths)>1
        for k in (2,3,4,5):
            t[f'turns_any_{k}plus']+=int(max(widths)>=k)
            t[f'turns_repeat_{k}plus']+=int(sum(w>=k for w in widths)>1)
            t[f'turns_mixing_single_and_{k}plus']+=int(1 in widths and max(widths)>=k)
            t[f'calls_in_{k}plus']+=sum(w for w in widths if w>=k)
        for b,w in zip(batches,widths):
            if w<2:
                continue
            durations=[f.get('duration_ms') for f in b['function_calls']]
            wall=b.get('duration_ms')
            if wall is None or wall<=0 or any(x is None or x<0 for x in durations):
                t['multi_no_duration']+=1
                continue
            t['multi_timed']+=1
            t['multi_total_gt_batch_1p2']+=int(sum(durations)>wall*1.2)
            t['multi_total_gt_batch_1p5']+=int(sum(durations)>wall*1.5)
    t['sessions_any_multi']+=int(session_many)

def summarize(day):
    counts=Counter()
    files=get_archive(day)
    with tarfile.open(mode='r:gz',fileobj=files) as archive:
        for member in archive:
            if member.isfile() and member.name.endswith('.jsonl.gz'):
                counts['shards']+=1
                with gzip.GzipFile(fileobj=archive.extractfile(member)) as rows:
                    for row in rows:
                        rec=json.loads(row)
                        assert rec['date']==day
                        observe(rec,counts)
    assert counts['batches']==sum(n for k,n in counts.items() if k.startswith('batches_'))
    assert counts['batches']-counts['batches_0']-counts['batches_1']==counts['multi_timed']+counts['multi_no_duration']
    return counts

if __name__=='__main__':
    total=Counter()
    for day in FILES:
        c=summarize(day)
        print(day, json.dumps(c,sort_keys=True),flush=True)
        total.update(c)
    print('total',json.dumps(total,sort_keys=True))
