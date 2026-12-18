#!/usr/bin/env python3
"""Restore only historically verified intrusion locations. Run on a separate copy, never directly on production."""
import argparse,base64,gzip,hashlib,json,copy
from pathlib import Path
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def at(obj,path):
 for k in path:obj=obj[k]
 return obj
def main():
 p=argparse.ArgumentParser();p.add_argument('--manifest',required=True);p.add_argument('--l',required=True);p.add_argument('--ls',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 manifest=Path(a.manifest);m=json.loads(manifest.read_text());assert m['schema']=='intrusion-exact-historical-restore-v1';roots={'l':Path(a.l),'ls':Path(a.ls)};out=Path(a.output)
 assert all(out.resolve()!=x.resolve() and out.resolve() not in x.resolve().parents and x.resolve() not in out.resolve().parents for x in roots.values())
 chunks=[]
 for z in m['parts']:
  data=(manifest.parent/z['file']).read_bytes();assert hashlib.sha256(data).hexdigest()==z['sha256'];chunks.append(data)
 raw=gzip.decompress(base64.b64decode(b''.join(chunks),validate=True));assert hashlib.sha256(raw).hexdigest()==m['payload_sha256'];d=json.loads(raw);assert d['schema']==m['schema']
 needle=d['needle'];drafts={};count=fields=0
 for key,r in d['docs'].items():
  layer,l=key.split(':');assert l.startswith('L') and l[1:].isdigit() and layer in roots
  obj=json.loads((roots[layer]/(l+'.json')).read_text());assert digest(obj)==r['base_sha256'],key;v=copy.deepcopy(obj)
  for f in r['fields']:
   path=f['path'];old=at(obj,path);assert isinstance(old,str) and digest(old)==f['old_sha256'] and old.count(needle)==len(f['changes'])
   text=old;end0=0
   for o in f['changes']:
    start=o['offset'];end=start+o['length'];assert start>=end0;end0=end
    assert old[start:end].startswith(needle) and all(x in '\u2069\u2068\u200f\u200e' for x in old[start+len(needle):end])
    assert digest({'left':old[max(0,start-90):start],'right':old[end:end+100]})==o['context_sha256']
    assert o['new'] in ('فقال:','قال:') and o['historical']['old'] in ('فقال:','فقال','قال:','فقال::','التعليق على المختصر في التفس ير فقال:')
   for o in reversed(f['changes']):
    start=o['offset'];end=start+o['length'];text=text[:start]+o['new']+text[end:];count+=1
   assert needle not in text
   at(v,path[:-1])[path[-1]]=text;fields+=1
  drafts[key]=v
 assert len(drafts)==m['docs'] and count==m['occurrences'] and fields==m['fields']
 for key,v in drafts.items():
  layer,l=key.split(':');p=out/layer/(l+'.json');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')))
 print(json.dumps({'docs':len(drafts),'fields':fields,'occurrences':count,'site_applied':False}))
if __name__=='__main__':main()
