"""Archive the fixed twelve-month frame separately from older checkpoints."""
from land import *
if __name__=='__main__':
    f=P/'sample/annual.parquet'
    report=json.loads((R/'population_year.json').read_bytes())
    assert not (P/'logs/gpu04_annual.json').exists()
    send('gpu04','annual',{'population/annual.parquet':f,'population/population_year.json':R/'population_year.json',
        'population/population_months.csv':R/'population_months.csv'})
    assert json.loads((P/'logs/gpu04_annual.json').read_bytes())['hashes']['phase2_20261225/population/annual.parquet']==report['frame_sha256']
