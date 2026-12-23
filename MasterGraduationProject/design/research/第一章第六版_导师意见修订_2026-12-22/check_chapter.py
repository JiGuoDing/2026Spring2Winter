"""Check current manuscript, tables, sources, graphics and the delivery seal. No writes."""
import re, subprocess, json, hashlib
from pathlib import Path
from collections import Counter
from urllib.parse import unquote
from xml.etree import ElementTree
from PIL import Image, ImageChops
import pymupdf

if not __debug__:
    raise RuntimeError('Enable Python assertions for verification.')
H=Path(__file__).resolve().parent
root=H.parents[2]
p=root/'thesis/ch1/第一章_改后初稿_第六版.md'
fig=p.parent/'figures/v6-revised'
s=p.read_text(encoding='utf8')
chart=json.loads((fig/'chart-data.json').read_bytes())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def seq(n):return [str(i) for i in range(1,n+1)]
assert re.findall(r'^## 1\.(\d+) ',s,re.M)==list('012345')
assert re.findall(r'^### 1\.(\d\.\d) ',s,re.M)==[f'{i}.{j}' for i,n in [(0,3),(2,2),(3,2),(4,5)] for j in range(1,n+1)]
assert '1.2.3 节' not in s and '1.3.3 节' not in s
assert re.findall(r'^\*\*算法 1-\d+　(.+?)\*\*',s,re.M)==[
    '融合业务语义与数据时效的回答安全复用判定','基于执行依赖的按需局部重执行','基于改进 GDSF 的异质缓存准入与淘汰']
for pat,n in [(r'^!\[图 1-(\d+)',8),(r'^\*\*表 1-(\d+)',9),(r'^\*\*算法 1-(\d+)',3),
              (r'^\*\*定义 1-(\d+)',4),(r'\\tag\{1-(\d+)\}',11)]:
    assert re.findall(pat,s,re.M)==seq(n),pat
for label,n in [('图',8),('表',9),('算法',3),('定义',4),('（',11)]:
    assert all(1<=int(v)<=n for v in re.findall(label+r' *1-(\d+)',s))
assert all('输入  ' in b and '输出  ' in b for b in re.findall('~~~text(.*?)~~~',s,re.S))
assert set(re.findall(r'\[\^([^]]+)\]',s))==set(re.findall(r'^\[\^([^]]+)\]:',s,re.M))
assert len(re.findall(r'^\[\^([^]]+)\]:',s,re.M))==13
for label in ['[1–3]','[4]','[5,6]','[7–11]','[12,13]','[14]','inside-our-in-house-data-agent/']:
    assert label in s
for path in [p,*H.glob('*.md'),root/'README.md',root/'design/current/README.md']:
    for link in re.findall(r'\]\(([^)]+)\)',path.read_text('utf8')):
        if link.startswith(('https://','http://','#')):continue
        if link=='SHA256SUMS.txt' and path==H/'README.md' and not (H/link).exists():
            continue  # check the seal separately below
        assert (path.parent/unquote(link.split('#')[0])).exists(),(path,link)
counts=Counter()
json.loads(subprocess.check_output(['pandoc',str(p),'-f','markdown','-t','json','--fail-if-warnings']),
           object_hook=lambda d:counts.update([d.get('t')]) or d)
for tag,n in dict(CodeBlock=3,Table=9,Figure=8,DisplayMath=11,Note=13,Header=19).items():
    assert counts[tag]==n,(tag,counts[tag])
assert all(s.count(table)==1 for table in chart['tables'].values()) and len(chart['tables'])==7
assert all(sha(root/f)==h for f,h in chart['sha256'].items())
for word in ['修复','双通过','临时提前项','8.84%','7.57%','20.27%','v5_exp2_combined','v5_tool_formal','基准测试流','未见改写测试流','基准流','改写流','原组','独立组']:
    assert word not in s,word
for f in [H/'figures.py',H/'实验设计.md',fig/'chart-data.json']:
    assert '修复' not in f.read_text('utf8')
for word in ['338 次','184 次','1,081,537 B','20.16%','28.52%','9.84%','8.90%','7.52%','6.72%','18.60%','2.88%','8.87%','21.02%']:
    assert word in s,word
print('PASS Pandoc, local links, 4 definitions, 11 equations, 3 algorithms, 13 notes, 9 tables, source hashes')
for k in seq(8):
    base='fig1-'+k+('-risk' if k=='1' else '')
    svg=fig/(base+'.svg')
    assert 'figures/v6-revised/'+svg.name in s
    assert ElementTree.parse(svg).getroot().tag.endswith('svg')
    src=svg.read_text('utf8')
    assert '修复' not in src and 'glyph0' not in src
    if k=='8':assert '按需局部重执行' in src
    with Image.open(svg.with_suffix('.png')) as raw:
        reference=raw.convert('L')
    for ext in ('.svg','.pdf','.png'):
        if ext=='.png':im=reference
        else:
            with pymupdf.open(svg.with_suffix(ext)) as doc:
                assert len(doc)==1
                page=doc[0]
                assert abs(page.rect.width/page.rect.height-reference.width/reference.height)<.02
                pix=page.get_pixmap(matrix=pymupdf.Matrix(2,2),colorspace=pymupdf.csGRAY)
                im=Image.frombytes('L',(pix.width,pix.height),pix.samples)
        box=ImageChops.invert(im).getbbox()
        assert min(box[:2])>0 and box[2]<im.width and box[3]<im.height,(base,ext,box)
        assert im.getextrema()[0]<120
print('PASS 8 figures in SVG/PDF/PNG: render, aspect ratio, nonempty and margins')
seal=H/'SHA256SUMS.txt'
if seal.exists():
    for line in seal.read_text('utf8').splitlines():
        h,k=line.split('  ',1)
        assert sha(root/k)==h,k
    print('PASS delivery manifest')
else:raise SystemExit('UNSEALED, pre-delivery check only')
