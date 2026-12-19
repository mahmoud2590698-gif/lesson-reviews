#!/usr/bin/env python3
"""Restore only historically confirmed Quranic intrusions and protect all verified real occurrences."""
import argparse,base64,gzip,hashlib,json,copy
from pathlib import Path
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def at(x,p):
 for k in p:x=x[k]
 return x
def main():
 p=argparse.ArgumentParser();p.add_argument('--manifest',required=True);p.add_argument('--l',required=True);p.add_argument('--ls',required=True);p.add_argument('--prior-output',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 manifest=Path(a.manifest);m=json.loads(manifest.read_text());assert m['schema']=='full-baqara2-historical-guarded-v1';roots={'l':Path(a.l),'ls':Path(a.ls)};prior=Path(a.prior_output);output=Path(a.output)
 assert all(output.resolve()!=x.resolve() and output.resolve() not in x.resolve().parents and x.resolve() not in output.resolve().parents for x in [*roots.values(),prior])
 chunks=[]
 for z in m['parts']:
  data=(manifest.parent/z['file']).read_bytes();assert hashlib.sha256(data).hexdigest()==z['sha256'];chunks.append(data)
 raw=gzip.decompress(base64.b64decode(b''.join(chunks),validate=True));assert hashlib.sha256(raw).hexdigest()==m['payload_sha256'];d=json.loads(raw);assert d['schema']==m['schema']
 needle=d['needle'];drafts={};changed=preserved=0
 for key,r in d['docs'].items():
  layer,l=key.split(':');assert l.startswith('L') and l[1:].isdigit() and layer in roots
  f=prior/layer/(l+'.json');obj=json.loads((f if f.exists() else roots[layer]/(l+'.json')).read_text());assert digest(obj)==r['base_sha256'],key;v=copy.deepcopy(obj)
  for f in r['fields']:
   path=f['path'];old=at(obj,path);assert isinstance(old,str) and digest(old)==f['old_sha256'];assert old.count(needle)==len(f['changes'])+len(f['preserve'])
   seen=set()
   for o in f['changes']+f['preserve']:
    i=o['offset'];e=i+len(needle);assert i not in seen and old[i:e]==needle;seen.add(i);assert digest({'left':old[max(0,i-90):i],'right':old[e:e+100]})==o['context_sha256']
   text=old
   for o in f['preserve']:assert o['historical']['old']==needle;preserved+=1
   for o in sorted(f['changes'],key=lambda x:x['offset'],reverse=True):
    assert o['historical']['old'] in ('قالوا في المختصر',)
    i=o['offset'];text=text[:i]+'قالوا في المختصر'+text[i+len(needle):];changed+=1
   assert text.count(needle)==len(f['preserve'])
   at(v,path[:-1])[path[-1]]=text
  if v!=obj:drafts[key]=v
 assert changed==m['replacements'] and preserved==m['preserved_correct_quran']
 for layer in roots:
  for f in (prior/layer).glob('L*.json'):
   k=layer+':'+f.stem
   if k not in drafts:drafts[k]=json.loads(f.read_text())
 for key,v in drafts.items():
  layer,l=key.split(':');p=output/layer/(l+'.json');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')))
 print(json.dumps({'replaced':changed,'correct_quran_preserved':preserved,'combined_output_docs':len(drafts),'site_applied':False}))
if __name__=='__main__':main()
