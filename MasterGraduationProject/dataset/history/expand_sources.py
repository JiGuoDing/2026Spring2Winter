"""Coverage batch, deliberately independent of the eventual random sample."""
from base import *
import fetch
def batch():
    rows_in=rows(R/'archive_routes.csv')
    idx=[3090,1,3100,800,2300,1300,2800,100,2600,1900,3000,3084]
    names={r['file']:r for r in inventory() if r.get('kind')=='text'}
    return [names[rows_in[i]['file']] for i in idx]
def run():
    for r in batch():
        print(now(),'start',r['file'],flush=True)
        fetch.run([r])
        assert valid(source(r['file']),r)
        print(now(),'ready',r['file'],flush=True)
if __name__=='__main__':run()
