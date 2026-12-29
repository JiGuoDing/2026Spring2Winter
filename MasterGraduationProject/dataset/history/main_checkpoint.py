from land import *
def upload():
    files={'core/finance.duckdb':P/'db/finance.duckdb','core/calendar.csv':T/'results/calendar.csv',
           'core/finance.csv':T/'results/finance.csv','core/questions.csv':T/'results/questions.csv',
           'core/opening.parquet':P/'identity/opening.parquet',
           'core/opening_links.parquet':P/'identity/opening_links.parquet',
           'core/states.parquet':P/'identity/states.parquet'}
    for name in ['opening.json','opening_checks.json','identity_build.json','financial_load.csv','week_parts.csv',
                 'week_verified.json','week_windows.json','archive_summary.json']:
        files['core/'+name]=R/name
    assert sha(files['core/opening.parquet'])==json.loads((R/'opening.json').read_bytes())['sha256']
    send('gpu04','core_checkpoints',files)
if __name__=='__main__':upload()
