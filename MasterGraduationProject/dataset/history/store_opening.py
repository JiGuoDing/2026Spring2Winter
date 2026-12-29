"""Archive pre-cutoff investigation tables on gpu04 with separate receipts. Start once checks finish."""
from store_coverage import group,wait_file,read
from population import S
from base import *

def publish():
    union=wait_file(R/'opening_union.json')
    assert not union['sample_drawn'] and not union['eligible_population']
    assert sum(union['origins'].values())==union['unique_ids']
    jan=read(R/'january_bridge.json')
    assert union['roster_pin']==jan['roster_pin'] and union['totals']['jan']==jan['observed_main_text']
    assert read(R/'roster_audit.json')['quiet_crosscheck']==read(R/'recovered_silent.json')['outcomes']
    ack=[]
    def checked(label,files,expected):
        entry=group('gpu04',label,files)
        hashes=read(P/'logs'/('gpu04_'+label+'.json'))['hashes']
        for k,h in expected.items():
            assert hashes['phase2_20261225/'+k]==h
        ack.append(entry)
        js(R/'opening_storage.json',dict(utc=now(),received=ack,complete=len(ack)==7))
    reports=['prefix_018','sensitivity','quiet_sensitivity','active_chains','active_replay','page_dispute',
             'roster_audit','roster_compare_015','january_bridge','cutoff_counts','recovered_silent',
             'boundary_check','silent_check','silent_preview','opening_union','sampling_design']
    files={'review_018/'+k+'.json':R/(k+'.json') for k in reports}
    for k in ['opening_union','active_chains','active_replay','audit_rosters','quiet_sensitivity','sensitivity',
              'silent_pages','boundary_check','publish_ranges','store_opening']:
        files['review_018/'+k+'.py']=D/(k+'.py')
    checked('opening_018_audit',files,{k:sha(p) for k,p in files.items()})
    for name in ['recovered_silent','active_replay','active_chains','opening_union','prefix_018']:
        key='population/'+name+'.parquet'
        h=read(R/(name+'.json'))['frame_sha256' if name=='prefix_018' else 'sha256']
        checked('opening_018_'+name,{key:S/(name+'.parquet')},{key:h})
    folder=S/read(S/'bridge_directory.json')['directory']
    expect={'population/january_bridge/'+n:h for n,h in jan['output_hashes'].items()}
    checked('opening_018_jan_bridge',{n:folder/Path(n).name for n in expect},expect)
if __name__=='__main__':publish()
