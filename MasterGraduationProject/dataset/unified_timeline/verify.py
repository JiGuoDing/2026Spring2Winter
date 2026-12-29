"""Offline acceptance checks against exported evidence; run with Python 3.11+."""
from pathlib import Path
import csv, json, hashlib
from datetime import date, datetime, timedelta
from collections import Counter

D=Path(__file__).resolve().parent
def data(filename):
    with (D/'results'/filename).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def run():
    assert __debug__
    days=data('calendar.csv')
    assert [x['day_utc'] for x in days]==[(date(2024,12,1)+timedelta(days=i)).isoformat() for i in range(97)]
    assert Counter(x['phase'] for x in days)=={'prehistory':62,'development':28,'holdout':7}
    wm=data('wiki_sources.csv')
    assert len(set(x['file'] for x in wm))==3761
    packages=[x for x in wm if x['kind']=='text']
    assert len(packages)==3449 and sum(int(x['bytes']) for x in packages)==197773638093
    assert all(len(x['official_sha256'])==64 for x in packages)
    assert all(x['local_sha256']==x['official_sha256'] for x in packages if x['local_sha256'])
    archived={x['file']:x for x in wm}
    traffic=data('traffic_sources.csv')
    assert len({x['url'] for x in traffic})==97*25 and all(int(x['bytes'])>0 for x in traffic)
    archived.update({x['file']:x for x in traffic})
    scans=list((D/'evidence').glob('*.bz2.json'))
    assert len(scans)==5
    for path in scans:
        z=json.loads(path.read_bytes())
        assert z['sha256']==archived[z['file']]['local_sha256']
        assert z['bytes']==int(archived[z['file']]['bytes'])
        if 'days' in z:
            assert sum(x['rows'] for x in z['days'].values())==z['counts']['input_rows']
            assert all(x['hours']==24 and x['unexpected_width']==0 for x in z['days'].values())
        else:
            assert len(z['hours'])==24 and sum(z['hours'])==z['counts']['views']
            assert not z['counts'].get('unparsed',0) and not z['counts'].get('bad_hour_rows',0)
    keys=json.loads((D/'evidence'/'key_overlap.json').read_bytes())
    assert 0<keys['shared_ids']<=keys['revision_page_ids']
    assert 0<keys['views_linked_to_same_day_revision']<=keys['views_with_page_id']
    filings=data('finance.csv')
    assert len(set(x['accession'] for x in filings))==40
    assert len(set(x['cik'] for x in filings))==20
    assert all(x['source_public_utc']=='unknown' and x['context_match']=='1' for x in filings)
    assert all(datetime.fromisoformat(x['accepted_utc'])<datetime.fromisoformat(x['assumed_replay_utc']) for x in filings)
    q=data('questions.csv')
    assert len({x['question_id'] for x in q})==len(q)==132
    assert all(int(x['matched'])==int(x['references'])>0 and x['answer_status']=='unverified' for x in q)
    assert {x['accession'] for x in q}<={x['accession'] for x in filings if x['role']=='source'}
    a=data('amendments.csv')
    assert len(a)==4 and sum(int(x['in_replay_before_end']) for x in a)==1
    delayed=[x['day_utc'] for x in days if x['view_assumed_release_utc'][:10] >
             (date.fromisoformat(x['day_utc'])+timedelta(days=2)).isoformat()]
    assert delayed==['2024-12-0'+str(i) for i in range(1,5)]
    for i,row in enumerate(days):
        day=row['day_utc']
        assert row['strict_visibility']=='unknown'
        assert int(row['event_hours'])==int(row['hourly_listed'])==24
        assert int(row['daily_user_listed'])==1
        assert row['event_first'][:10]==row['event_last'][:10]==day
        assert int(row['event_rows'])>=int(row['revision_rows'])+int(row['page_rows'])
        seen=[x for x in filings if x['accepted_utc'][:10]<day]
        assert len(seen)==int(row['sec_assumed_total'])
        assert len(set(x['cik'] for x in seen))==int(row['issuers'])
        if i>=62:
            prior=days[i-61:i-1]
            assert len(prior)==int(row['prior_60_scheduled'])==60
            assert prior[0]['day_utc']==row['prior_60_start']
            assert days[i-1]['day_utc']==row['prior_60_end_exclusive']
            assert all(x['view_assumed_release_utc'][:10]<=day for x in prior)
    assert days[62]['sec_assumed_total']=='20' and days[-1]['sec_assumed_total']=='34'
    assert sum(int(x['sec_received']) for x in days[62:])==14
    assert sum(int(x['sec_assumed_added']) for x in days[62:])==15
    assert sum(int(x['view_payload_checked']) for x in days)==1
    assert all(int(x['sec_cited_questions'])==132 for x in days[62:])
    assert all(int(x['candidate_questions'])==0 for x in filings
               if '2025-02-01'<=x['assumed_replay_utc']<'2025-03-08')
    assert next(x for x in days if x['day_utc']=='2025-02-21')['view_assumed_release_utc']=='2025-02-23T00:00:00Z'
    assert next(x for x in days if x['day_utc']=='2025-02-22')['sec_added_accessions'].split('|').count('0001628280-25-006984')==1
    if (D/'SHA256SUMS').exists():
        for line in (D/'SHA256SUMS').read_text(encoding='utf8').splitlines():
            expected,name=line.split('  ',1)
            assert hashlib.sha256((D/name).read_bytes()).hexdigest()==expected,name
    print('PASS: 97 UTC days; 35 candidate days; 60 prior dates scheduled per day; 40 filings; 132 citation chains; strict public timestamps unknown.')

if __name__=='__main__':
    run()
