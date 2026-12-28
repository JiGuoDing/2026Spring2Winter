"""Freeze exploratory thresholds and simple models using only the normal validation trajectory."""
import sys
import scipy
from scipy.optimize import minimize
from scipy.special import expit
from .features import *

def matrix(x,names):return np.column_stack([np.log1p(x[k]) for k in names])

def fit(data,names):
    a=matrix(data,names);y=data['y']
    mu=a.mean(0);scale=a.std(0);scale[scale<1e-9]=1
    a=(a-mu)/scale
    def loss(b):
        z=b[0]+a@b[1:]
        delta=expit(z)-y
        return np.logaddexp(0,z).sum()-z@y+5*b[1:]@b[1:],np.r_[delta.sum(),a.T@delta+10*b[1:]]
    res=minimize(loss,np.zeros(a.shape[1]+1),jac=True,method='L-BFGS-B')
    assert res.success
    return dict(names=names,mu=mu.tolist(),scale=scale.tolist(),coef=res.x.tolist())
def predict(data,m):
    b=np.asarray(m['coef'])
    return expit(b[0]+((matrix(data,m['names'])-m['mu'])/m['scale'])@b[1:])
def threshold(a):
    values,n=np.unique(a,return_counts=True)
    if len(n)==1:return None
    return float(values[1:][np.argmin(abs(n[::-1].cumsum()[::-1][1:]/len(a)-.25))])
def main(root):
    rates=daily()
    d=dataset(VAL,'primary',rates)
    assert len(d['y'])==4089 and d['y'].sum()==66
    models={name:fit(d,fields) for name,fields in MODELS.items()}
    for k,m in models.items():d[k]=predict(d,m)
    cuts={k:threshold(d[k]) for k in [*FEATURES,*MODELS]}
    config=dict(validation=VAL,n=len(d['y']),stale=int(d['y'].sum()),features=FEATURES,models=models,cuts=cuts,
        rates=rates,main='normal, adaptive, current accepted hits',sensitivity=['heavy','uncapped'],
        direction='higher raw value or predicted score = higher risk, no test-driven reversal',
        threshold='closest attainable nontrivial upper group to 25% on validation, include ties',
        stability='both groups present and high risk rate > low in all six streams, and both workload 95% block intervals for gap above zero',
        resampling='within each stream nonoverlapping original request positions, pairs of counts; descriptive, no multiplicity correction',
        blocks=[500,1500],draws=10000,seed=42,chapter=digest(CHAPTER),
        sources={p.name:digest(p) for p in HERE.glob('*.py')},python=sys.version,numpy=np.__version__,scipy=scipy.__version__,
        validated=datetime.now().astimezone().isoformat())
    root.mkdir()
    save(root/'locked.json',config)
    print(cuts)
    print('Validation hits and distinct stale sources:',len(d['y']),len(set(d['source'][d['y']==1])))
if __name__=='__main__':
    if not __debug__ or not sys.argv[1].isidentifier():raise ValueError()
    main(HERE/sys.argv[1])
