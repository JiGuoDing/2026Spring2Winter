"""Checked entry point for individual queries over the frozen bizsource420 views."""
from datetime import date,timedelta
from pathlib import Path
from .reference import execute_query

SCRIPTS=Path(__file__).resolve().parent
COVERED_FROM=date(2025,1,17)
COVERED_UNTIL=date(2025,1,31)

def query_opening(db, name, params):
    """Caller supplies the same five approved, snapshot-filtered DuckDB relations as node_audience."""
    paths={f.stem:f for f in SCRIPTS.glob('*.sql')}
    if name not in paths:
        raise ValueError('Unknown opening query')
    start,split,stop=(date.fromisoformat(params[key]) for key in ('start','split','stop'))
    width=stop-split
    if width!=split-start or width<timedelta(days=2):
        raise ValueError('Expected equal periods of at least two calendar days')
    if start<COVERED_FROM or stop>COVERED_UNTIL:
        raise ValueError('Dates exceed the coverage of bizsource420')
    bound=dict(params,start=start.isoformat(),split=split.isoformat(),stop=stop.isoformat())
    sql=paths[name].read_text(encoding='utf8')
    for key in ('k','min_members'):
        if '$'+key in sql and (type(bound.get(key)) is not int or bound[key]<1):
            raise ValueError('Expected a positive integer for '+key)
    return execute_query(db,sql,bound)
