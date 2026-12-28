from collect import *
from collections import Counter
def inventory():
 out=[];raw={}
 for i in range(8):
  fn=f'archive{i}.html' if i else 'community.html'
  p=get(fn,E+(f'/Archive_{i}' if i else ''))
  s=soup(p)
  url=next(x['href'] for x in s.select('a[href]') if 'title=Wikipedia:Request_a_query' in x['href'] and 'oldid=' in x['href'] and 'diff=' not in x['href'])
  for j,h in enumerate(s.select('.mw-parser-output h2'),1):
   sec=h.find_parent('section');assert sec and len(sec.select('h2'))==1
   uid=f'{i}{j:02d}'
   title=h.get_text(strip=True)
   text=' '.join(sec.stripped_strings)
   qs=sorted(set(int(m[1]) for a in sec.select('a[href]') if (m:=re.search(r'quarry\.(?:wmflabs|wmcloud)\.org/(?:query|history)/(\d+)',a['href']))))
   date=h.get('data-mw-thread-id','')
   date=re.sub(r'[^0-9]','',date.split('T')[-2][-10:]) if date.endswith('Z') and 'T' in date else date[-14:-6]
   raw[uid]=text
   out.append(dict(section=uid,oldid=url.split('oldid=')[-1].split('&')[0],section_no=j,day=date if re.fullmatch(r'20\d{6}',date) else '',links=len(qs),quarry='|'.join(map(str,qs)),comments=len(sec.select('[data-mw-comment-start]'))-1,
     code=bool(re.search(r'\bselect\b.{1,500}\bfrom\b',text,re.I)),text_hint=bool(re.search(r'\b(wikitext|insource|regular expression|regex|full text|source text)\b',text,re.I)),sample=0))
 # Stratify by epoch and presence of a Quarry link, allocate proportionally.
 strata={}
 for x in out:strata.setdefault((x['section'][0],bool(x['links'])),[]).append(x)
 alloc={k:200*len(v)/len(out) for k,v in strata.items()}
 rem=200-sum(int(x) for x in alloc.values())
 extra=sorted(alloc,key=lambda k:-(alloc[k]%1))[:rem]
 for k,v in strata.items():
  for x in sorted(v,key=lambda x:hashlib.sha256(('audit-v1/'+x['section']).encode()).digest())[:int(alloc[k])+(k in extra)]:x['sample']=1
 write('community.csv',out)
 (R/'topics.json').write_text(json.dumps(raw,ensure_ascii=False),encoding='utf-8')
 print(len(out),sum(x['sample'] for x in out),len(set(i for x in out for i in x['quarry'].split('|') if i)),Counter(bool(x['links']) for x in out))
if __name__=='__main__':inventory()
