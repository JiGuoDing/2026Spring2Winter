"""Helpers for trusted executors. These do not create snapshots or execute SQL."""
from datetime import date, datetime, timedelta

_INTEGER_BITS = {'TINYINT': 8, 'INTEGER': 32, 'BIGINT': 64, 'HUGEINT': 128}
_TYPES = {'DATE': date, 'TIMESTAMP': datetime, 'VARCHAR': str, 'BOOLEAN': bool}


def _compatible(value, kind):
    if kind in _INTEGER_BITS:
        limit = 1 << (_INTEGER_BITS[kind] - 1)
        return type(value) is int and -limit <= value < limit
    return type(value) is _TYPES[kind] and (kind != 'TIMESTAMP' or value.tzinfo is None)


def bind(entry, values, *, tenant, arrival, as_of, rules):
    """Accept a trusted UTC context, use current authorization even for historical queries."""
    if not all(_compatible(t, 'TIMESTAMP') for t in (arrival, as_of)) or as_of > arrival:
        raise ValueError('Expected UTC datetime values with as_of <= arrival')
    if not any(name == tenant and scope == entry['scope'] and
               datetime.fromisoformat(begin) <= arrival < datetime.fromisoformat(end)
               for name, scope, begin, end in rules):
        raise PermissionError('Inactive tenant scope')
    profile = entry['time_profile']
    if profile == 'opening':
        if as_of != datetime(2025, 2, 1):
            raise ValueError('Opening fixture only')
    elif profile in ('daily', 'revision'):
        if not datetime(2025, 2, 1) <= as_of < datetime(2025, 3, 1):
            raise ValueError('Outside verified Wikimedia dates')
        if profile == 'daily' and as_of != datetime.combine(as_of.date(), datetime.min.time()):
            raise ValueError('Day-start snapshot only')
    elif profile == 'filings':
        if as_of != arrival:
            raise ValueError('Filing SQL binds policy and visibility to the same clock')
    else:
        raise ValueError('Unknown time profile')
    inputs = entry['inputs']
    if values.keys() != inputs.keys() - {'tenant', 'clock'}:
        raise ValueError('Missing, additional or untrusted parameters')
    trusted = {'tenant': tenant, 'clock': arrival}
    bound = {}
    for name, field in inputs.items():
        value = trusted[name] if name in trusted else values[name]
        kind = field['type']
        if kind == 'DATE' and type(value) is str:
            value = date.fromisoformat(value)
        if not _compatible(value, kind) or (kind == 'INTEGER' and value <= 0):
            raise ValueError('Invalid parameter: ' + name)
        bound[name] = value
    if 'start' in bound:
        start, stop = bound['start'], bound['stop']
        if not start < stop:
            raise ValueError('Non-positive window')
        if 'split' in bound and bound['split'] - start != stop - bound['split']:
            raise ValueError('Expected two equal half windows')
        if profile == 'opening':
            if start < date(2025, 1, 17) or stop > date(2025, 1, 31):
                raise ValueError('Outside opening input coverage')
        elif stop != as_of.date() - timedelta(days=1) or (stop - start).days not in (6, 14):
            raise ValueError('Outside verified rolling windows')
    return bound


def check_rows(entry, columns, rows):
    """Check ordered result metadata and Python values before transport encoding."""
    expected = entry['outputs']
    spec = [(x['sql_name'], x['type']) for x in expected]
    if [(x[0], str(x[1])) for x in columns] != spec:
        raise ValueError('Unexpected SQL output schema')
    for i, row in enumerate(rows):
        if len(row) != len(expected):
            raise ValueError(f'Unexpected row width: {i}')
        for value, col in zip(row, expected):
            if value is not None and not _compatible(value, col['type']):
                raise ValueError(f"Invalid value type at row {i}, column {col['name']}")
