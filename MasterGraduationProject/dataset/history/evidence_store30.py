"""Store the two compact reviews separately from the data, without replacing earlier receipts."""
from base import D,P,R,sha
from jan_ranges import read
from archive_frame29 import bundle
import sys
def collect(label):
    root=P/'tail3108'
    files=[D/'evidence_store30.py']
    if label=='identity_evidence30':
        names='exception30 owner_bridge30 role_bridge30 name_path30 outside_owner30 frame_bridge30'.split()
        assert sha(R/'frame_bridge30.json')=='e6825c47dd12537ddea9562cec8b88807d312881c3dfe903a4bef448e299adc1'
        for n in names:
            report=R/(n+'.json');data=root/(n+'.jsonl.gz');info=read(report)
            assert sha(data)==info['details_sha256'] and sha(D/(n+'.py'))==info['script'],n
            files.extend([report,data,D/(n+'.py')])
            if n!='outside_owner30':files.append(D/('test_'+n+'.py'))
        for n,k,field in [('owner_bridge30','source','source_sha256'),('role_bridge30','sources','sources_sha256'),
                ('role_bridge30','moves','moves_sha256'),('exception30','source','context_sha256'),('outside_owner30','source','source_sha256')]:
            p=root/(n+'_'+k+'.json.gz')
            assert sha(p)==read(R/(n+'.json'))[field],n
            files.append(p)
        files.append(R/'public_recheck30_storage.json')
    else:
        assert label=='equiv_evidence30' and sha(R/'opportunity30.json')=='802f04c63064cdc59f27b4aa0dab821dc7226bac060a9235506526ab387798fa'
        files.extend(D/(n+'.py') for n in ('compare_equiv30 test_compare_equiv30 opportunity30 '
            'filing_equiv30 filing_equiv30_audit filing_equiv30_boundaries filing_equiv30_linked test_filing_equiv30 '
            'wiki_equiv30 wiki_equiv30_audit wiki_equiv30_boundaries wiki_equiv30_linked wiki_equiv30_check_linked test_wiki_equiv30').split())
        files.extend(R/(n+'.json') for n in ('compare_equiv30_grow29 compare_equiv30_linked30 opportunity30 '
            'filing_equiv30_grow29 filing_equiv30_linked filing_equiv30_boundaries wiki_equiv30 wiki_equiv30_linked linked30_storage').split())
        files.append(P/'grow29/compare_equiv30.py')
        assert sha(files[-1])==read(R/'compare_equiv30_grow29.json')['source']['compare_equiv30.py']
        assert all(sha(D/f)==v for f,v in read(R/'compare_equiv30_linked30.json')['source'].items())
    assert all(p.is_file() for p in files) and len(set(files))==len(files)
    return {p.relative_to(D).as_posix():p for p in files}
def run(write):
    for label in ('identity_evidence30','equiv_evidence30'):
        paths=collect(label)
        print(label,len(paths),bundle(label,paths,write,R/(label+'_storage.json')))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
