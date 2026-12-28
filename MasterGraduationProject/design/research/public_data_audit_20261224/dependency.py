"""Static triage. Never execute external SQL. Only known table names are included."""
from collect import *
import sqlglot
from sqlglot import exp
import collections,logging
logging.disable(logging.WARNING)
tags={
'event':'page revision actor user comment revision_userindex revision_actor_temp revision_comment_temp user_groups user_former_groups user_groups_userindex',
'links':'category categorylinks linktarget pagelinks templatelinks imagelinks iwlinks redirect externallinks page_props langlinks page_restrictions page_links_updated',
'logs':'logging logging_logindex logging_userindex logging_compat recentchanges recentchanges_userindex archive archive_userindex change_tag change_tag_def tags valid_tag block blocks block_target ipblocks protected_titles restriction user_properties user_properties_userindex',
'media':'image oldimage filearchive globalimagelinks categorylinks_old',
'other':'wb_items_per_site wb_terms wbt_term_in_lang wbt_text wbt_item_terms wb_entity_per_page externallinks_global globaluser localuser actor_revision revision_userindex_view linter page_assessments page_assessments_projects pagetriage_page pagetriage_page_tags flaggedpages flaggedrevs sites site_identifiers'}
names={t:k for k,s in tags.items() for t in s.split()}
def profile(sql):
 sql=re.sub(r'(?m)^\s*#.*$','',sql)
 nodes=sqlglot.parse(sql,read='mysql')
 nodes=[x for x in nodes if x is not None]
 if not nodes:raise ValueError()
 ctes={x.alias.lower() for n in nodes for x in n.find_all(exp.CTE)}
 parts=[x for n in nodes for x in n.find_all(exp.Table) if x.name.lower() not in ctes]
 ts=set(t.name.lower() for t in parts)
 classes=set(names.get(t,'unknown') for t in ts)
 kinds='|'.join(sorted(classes))
 # Any unmatched or dynamic reference stays unverified, never promoted to executable SQL.
 return dict(parsed=1,tables='|'.join(sorted(t for t in ts if t in names)),groups=kinds,
             unknown=len(ts-set(names)),table_count=len(ts),multi=int(len(nodes)>1),has_join=int(any(n.find(exp.Join) is not None for n in nodes)),
             relative_time=int(bool(re.search(r'\b(now|curdate|current_date|current_timestamp|utc_timestamp|utc_date|sysdate)\b',sql,re.I))),
             qualified=int(any(t.db for t in parts)))
if __name__=='__main__':
 out=[]
 for row in csv.DictReader(open('query_frame.csv',encoding='utf-8-sig')):
  q=row['qid'];f=R/f'qquery_{q}_meta'
  x=dict(query=q,section=row['section'],rev='',run='',status='unavailable',registered='',revision_time='',db='',parent='',sql_sha256='',parsed=0,tables='',groups='',unknown='',table_count='',multi='',has_join='',relative_time='',qualified='')
  if f.exists():
   j=json.loads(f.read_bytes());v=j['latest_rev'] or {};r=j['latest_run'] or {};query=j['query']
   assert str(query['id'])==q
   if not query.get('published'):x['status']='unpublished';out.append(x);continue
   sql=v.get('sql') or ''
   if r:assert v['latest_run']==r['id']
   x.update(rev=v.get('id'),run=r.get('id'),status=r.get('status','missing'),registered=r.get('timestamp') or '',revision_time=v.get('timestamp') or '',db=v.get('query_database') or '',parent=query.get('parent') or '',sql_sha256=hashlib.sha256(sql.strip().encode()).hexdigest() if sql.strip() else '')
   try:x.update(profile(sql))
   except (ValueError,RecursionError,sqlglot.errors.SqlglotError):pass
  out.append(x)
 write('sql_audit.csv',out)
 print(len(out),collections.Counter(x['status'] for x in out),collections.Counter(x['groups'] for x in out).most_common(9))

