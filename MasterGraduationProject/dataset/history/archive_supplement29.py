"""Reconcile immutable supporting files, publish to two separate audit directories."""
from base import P,D,R,sha
from archive_frame29 import bundle
from jan_ranges import read
import sys

PINS=dict(missing_feb29='074c24f43738b40ba0ff65b68c521c58d6809b5db57ebc3c8bc874de9f09203d',
    uncertain_identity29='c5b38f2bd408702e8c675f97b95336835a9c85fe8c55b6bcbdd9259791a7bc7b',
    pending_api29='9bf006acb14885f0eb1bc3e1a1d8ed24a2bd4a76ea19044c2ae7d90a5361c147',
    sampling_ready29='69c69c60d3a8edbbb2918884d2d5b89396cf6632614d2170eee07dd9ae8ee960')
HOME=P/'tail3108'
def run(write):
    assert __debug__
    files=[D/'archive_supplement29.py']
    docs={}
    for name,h in PINS.items():
        p=R/(name+'.json');assert sha(p)==h
        d=read(p)
        assert not d['draw_allowed'] and not d['integrated']
        assert sha(D/(name+'.py'))==d['script']
        docs[name]=d
        files.extend([p,D/(name+'.py'),D/('test_'+name+'.py')])
    audit=docs['sampling_ready29']
    source=docs['pending_api29'];m=docs['missing_feb29'];u=docs['uncertain_identity29']
    extra={'sampling_ready29_source.json':'6b60dcaaf423ed5ca0b18c586b7ac39ac9a0984da41b8129f99d1342266cafa0',
           'sampling_ready29_extra.json':'413370a909fdc7df0fc6931607cc741c879783c4500b10d3598472951041086c',
           'replay_identity29_support.json':'1de4665576e6c5bb03f8f1bd94e958dc8b1a6455ae487cfbef7b844732280c4c',
           'replay_identity29_source.json.gz':'be70cef296dd645892683c9b55bdeb64f1453382d8f73262be577ad86367496d',
           'replay_identity29.jsonl.gz':'7225ed27fd7cd9856c586fccf741da8d5eb4eadd3c7bf78a349571aaca40f615',
           'uncertain_identity29_sources.json.gz':u['detail_sha256'],
           'uncertain_identity29_diagnostic.json.gz':u['post_diagnostic_sha256'],
           'missing_feb29.jsonl.gz':m['details_sha256'],**m['extracts'],
           'pending_api29/observations.jsonl.gz':source['details_sha256'],
           **{'pending_api29/'+f:h for f,h in source['batches'].items()}}
    assert len(source['batches'])==15 and source['returned']==300
    for name,h in extra.items():
        p=HOME/name;assert sha(p)==h,name
        files.append(p)
    csv=R/'sampling_ready29.csv'
    assert sha(csv)==audit['csv_sha256']
    files.append(csv)
    paths={p.name:p for p in files};assert len(paths)==len(files)
    print(bundle('sampling_audit29',paths,write,R/'sampling_audit29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
