import json,re,glob,hashlib,html,unicodedata as U
from pathlib import Path

def visible(s):return html.unescape(re.sub(r'<[^>]+>','',s))
def key(s):
 s=re.sub(r'^(?:(?:آية|حديث|تنبيه|تعليق|شاهد)\s*[:：]?\s*)+', '',s.strip())
 return ''.join(c for c in U.normalize('NFKC',s) if U.category(c)[0] in 'LN')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
out={}
for f in sorted(glob.glob('L*.html')):
 k=f[:-5];s=Path(f).read_text(); data=json.loads(Path(k+'.json').read_text())
 m=re.search(r'window\.NOTES\s*=\s*',s)
 pop=json.JSONDecoder().raw_decode(s[m.end():])[0] if m else {}
 bottom={a:visible(re.sub(r'<a[^>]*class="fn-back"[^>]*>.*?</a>','',b,flags=re.S)).replace('↩','').strip() for a,b in re.findall(r'<li id="fn-(\d+)"[^>]*>(.*?)</li>',s,re.S)}
 notes=[n[0] if isinstance(n,list) else n.get('text','') for n in data.get('notes',[])]
 rows=[]
 for a in re.finditer(r'<sup class="fr"[^>]*><a data-fn="(\d+)"[^>]*>[^<]*</a></sup>',s):
  i=a[1];x=pop.get(i,'');t=bottom.get(i,''); before=visible(s[max(0,a.start()-90):a.start()]);after=visible(s[a.end():a.end()+90])
  candidates=[j+1 for j,v in enumerate(notes) if key(v)==key(x) and key(x)] 
  rows.append(dict(number=int(i),popup_present=i in pop,bottom_present=i in bottom,popup_bottom_equal=bool(x and t and key(x)==key(t)),index_matches=bool(int(i)<=len(notes) and key(notes[int(i)-1])==key(x) and key(x)),raw_index_candidates=candidates,before=before[-45:],after=after[:45],splits_grapheme=bool(after and U.category(after[0]).startswith('M'))))
 out[k]={'sha256_html':sha(f),'sha256_json':sha(k+'.json'),'marker_count':len(rows),'rows':rows}
Path('trace.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
for k,x in out.items():
 rs=x['rows'];print(k,len(rs),sum(y['popup_bottom_equal'] for y in rs),sum(not y['index_matches'] and len(y['raw_index_candidates'])==1 for y in rs), [(y['number'],y['raw_index_candidates']) for y in rs if not y['index_matches'] and len(y['raw_index_candidates'])!=1],[(y['number'],y['before'][-20:],y['after'][:14]) for y in rs if y['splits_grapheme']])
