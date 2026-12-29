"""Build a versioned, immutable Parquet mirror of the archived 10-K catalog.

Run with --publish to export and send new files only. With --remote, compare
the remote copy to the accepted receipt without exporting or writing. Default
mode checks the local source, script, and receipt without connecting to SSH.
"""
from pathlib import Path
import datetime,hashlib,inspect,json,shlex,subprocess,sys

HERE=Path(__file__).resolve().parent
HISTORY=HERE.parents[1]
SRC=HISTORY/'private/db/finance.duckdb'
RECEIPT=HISTORY/'results/finance_portable_v1.json'
SOURCE='260fbc3b9bad4b5e901fe1ccb4050bb16372de5fcf1e4eec377caeef3f27a1bb'
CONTROL='e1a2cd57f9e849a9c79d04fbf86458522dbd8036c0256c42443466e746bef866'
ROOT='/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
LABEL='financePortableV1'
COUNTS={'filing':40,'fact':79668,'question_ref':132,'amendment':4,'numeric_fact':25661}

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for b in iter(lambda:stream.read(1<<20),b''):
            h.update(b)
    return h.hexdigest()

def fingerprint(db,table):
    # Avoid sorting the original XML blobs. Bind every blob to the archived
    # per-accession digest and include the recalculated hash in the row stream.
    columns=[list(r[:2]) for r in db.execute(f'describe {table}').fetchall()]
    if table=='filing':
        assert db.execute('select count(*) from filing where sha256(source_xml) is distinct from sha256 or source_xml is null').fetchone()==(0,)
        fields='* exclude(source_xml),sha256(source_xml),octet_length(source_xml)'
    else:
        fields='*'
    cursor=db.execute(f'select {fields} from {table} order by all asc nulls last')
    h=hashlib.sha256()
    count=0
    for batch in iter(lambda:cursor.fetchmany(1024),[]):
        for row in batch:
            h.update(json.dumps(row,ensure_ascii=False,default=str,separators=(',',':')).encode()+b'\n')
        count+=len(batch)
    assert count==COUNTS[table] and columns
    return dict(schema=columns,rows=count,ordered_sha256=h.hexdigest())

def export():
    sys.path.insert(0,str(HISTORY.parents[1]/'design/research/public_data_audit_20261224/.deps'))
    import duckdb
    assert duckdb.__version__=='2.0.1'
    stage=HERE/'portable_staging'
    stage.mkdir(exist_ok=True)
    assert stage.resolve()==stage
    ignore=stage/'.gitignore'
    if not ignore.exists():
        with ignore.open('x',encoding='ascii') as f:
            f.write('*\n')
    assert ignore.read_text().strip()=='*'
    files={}
    with duckdb.connect(str(SRC),read_only=True,config={'threads':1,'memory_limit':'512MB','max_temp_directory_size':'0B'}) as db:
        assert set(COUNTS)=={r[0] for r in db.execute('show tables').fetchall()}
        for table in COUNTS:
            info=fingerprint(db,table)
            path=stage/(table+'.parquet')
            assert path.resolve()==path
            target=path.as_posix().replace("'","''")
            if not path.exists():
                db.execute(f"copy {table} to '{target}' (format parquet,compression zstd,row_group_size 8192)")
            mirror='mirror_'+table
            db.execute(f"create temp view {mirror} as from read_parquet('{target}')")
            # Compare all values with multiplicities in a common engine, then
            # recheck a canonical ordered row digest on the older runtime.
            fields='* exclude(source_xml),sha256(source_xml),octet_length(source_xml)' if table=='filing' else '*'
            assert [list(r[:2]) for r in db.execute(f'describe {mirror}').fetchall()]==info['schema']
            for left,right in [(table,mirror),(mirror,table)]:
                assert db.execute(f'select {fields} from {left} except all select {fields} from {right} limit 1').fetchall()==[]
            files[path.name]=dict(info,sha256=sha(path),bytes=path.stat().st_size)
    assert sha(SRC)==SOURCE
    return files,b''.join((stage/name).read_bytes() for name in files)

def receive(args):
    import socket,shutil
    root=Path.cwd()
    assert root==Path(args['root'])==root.resolve() and socket.gethostname().split('.')[0]=='gpu04'
    assert sha(root/'core/finance.duckdb')==args['source_sha256']
    assert sha(root/'control/node_audit.py')==args['control_sha256']
    sys.path[:0]=['runtime/python313','control']
    import duckdb
    from node_audit import record
    assert duckdb.__version__=='1.4.3'
    label=args['label']
    folder=root/label
    assert label=='financePortableV1' and folder.resolve()==folder
    files=args['files']
    assert set(files)=={table+'.parquet' for table in COUNTS}
    paths=[folder/name for name in files]
    new=args['publish'] and not folder.exists()
    if args['publish']:
        data=sys.stdin.buffer.read()
        offset=0
        chunks={}
        for name,info in files.items():
            chunk=data[offset:offset+info['bytes']]
            assert len(chunk)==info['bytes'] and hashlib.sha256(chunk).hexdigest()==info['sha256']
            chunks[name]=chunk
            offset+=len(chunk)
        assert offset==len(data)
    if new:
        assert shutil.disk_usage(root).free>10**12
        assert not list(root.glob('UPLOAD_SHA256_*_'+label+'.txt'))
        folder.mkdir(exist_ok=False)
        for name,content in chunks.items():
            with (folder/name).open('xb') as stream:
                stream.write(content)
    assert set(folder.iterdir())==set(paths)
    with duckdb.connect(':memory:',config={'threads':1,'memory_limit':'256MB','max_temp_directory_size':'0B'}) as db:
        for path in paths:
            assert path.resolve()==path and path.is_file()
            info=files[path.name]
            assert path.stat().st_size==info['bytes'] and sha(path)==info['sha256']
            db.execute(f"create view {path.stem} as from read_parquet('{path}')")
            derived=fingerprint(db,path.stem)
            assert all(info[k]==v for k,v in derived.items()),path.name
        # The fifth file represents the source view as of this snapshot.
        db.execute("""create view rebuilt as select accession,tag,start_day,end_day,span,unit,min(scaled) amount,
            count(*) as evidence_rows from fact where status='parsed' group by all having count(distinct scaled)=1""")
        for left,right in [('rebuilt','numeric_fact'),('numeric_fact','rebuilt')]:
            assert not db.execute(f'from {left} except all from {right} limit 1').fetchall()
    if new:
        record(label,paths,'核准的财报只读库 core/finance.duckdb',
               '逐表比对列名、类型、行数、全行摘要与原件摘要，复算简单数值事实视图')
    proof,=root.glob('UPLOAD_SHA256_*_'+label+'.txt')
    entries={p:h for h,p in (line.split('  ',1) for line in proof.read_text().splitlines())}
    assert entries=={str(p.relative_to(root.parent)):files[p.name]['sha256'] for p in paths}
    print(json.dumps(dict(manifest=str(proof.relative_to(root.parent)),manifest_sha256=sha(proof),reader=duckdb.__version__)))

def remote(files,content=None):
    args=dict(files=files,root=ROOT,source_sha256=SOURCE,control_sha256=CONTROL,label=LABEL,publish=content is not None)
    program='import json,sys,hashlib\nfrom pathlib import Path\nCOUNTS='+repr(COUNTS)+'\n'
    program+='\n'.join(inspect.getsource(f) for f in [sha,fingerprint,receive])
    program+='\nreceive('+repr(args)+')\n'
    command=f'cd {ROOT} && nice -n 15 env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /data1/jgd/software/miniconda3/bin/python -B -c '+shlex.quote(program)
    proc=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','gpu04',command],
                        input=content or b'',stdout=subprocess.PIPE,timeout=180,check=True)
    return json.loads(proc.stdout)

def run(mode):
    if not __debug__:
        raise RuntimeError('Validation requires Python assertions')
    assert sha(SRC)==SOURCE
    if mode==['--publish'] and not RECEIPT.exists():
        files,content=export()
        result=remote(files,content)
        report=dict(result,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),host='gpu04',
                    remote_dir=ROOT+'/'+LABEL,source_sha256=SOURCE,writer='2.0.1',files=files,
                    script_sha256=sha(Path(__file__)),sample_drawn=False,requests_generated=False)
        with RECEIPT.open('x',encoding='utf8') as f:
            json.dump(report,f,indent=2)
    elif mode in (['--publish'],['--remote']):
        report=json.loads(RECEIPT.read_bytes())
        result=remote(report['files'])
        assert all(report[k]==v for k,v in result.items())
    elif mode:
        raise SystemExit('Usage: python portable.py [--publish|--remote]')
    report=json.loads(RECEIPT.read_bytes())
    assert report['script_sha256']==sha(Path(__file__)) and report['source_sha256']==SOURCE
    assert report['reader']=='1.4.3' and report['writer']=='2.0.1'
    assert {Path(k).stem:v['rows'] for k,v in report['files'].items()}==COUNTS
    print(report['manifest'],sum(v['bytes'] for v in report['files'].values()))

if __name__=='__main__':
    run(sys.argv[1:])
