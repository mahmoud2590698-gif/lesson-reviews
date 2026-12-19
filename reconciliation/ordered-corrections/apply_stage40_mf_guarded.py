#!/usr/bin/env python3
"""Apply reviewed stage40 anchor parity to NEW local output files only.
Requires exact data snapshots and body files after other prepared structural changes.
No network, no publication, no mutation of input files.
"""
import argparse,base64,gzip,hashlib,json
from pathlib import Path
def canonical(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def at(x,path):
 for k in path:x=x[k]
 return x
def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--manifest',type=Path,required=True)
 p.add_argument('--lesson-dir',type=Path,required=True,help='Directory of lesson-specific ls JSONs')
 p.add_argument('--global-dir',type=Path,required=True,help='Directory of lamha_fawaid.json and mukhtasar_fawaid.json')
 p.add_argument('--body-dir',type=Path,required=True,help='Directory of l JSONs after reviewed body changes')
 p.add_argument('--output-dir',type=Path,required=True,help='New, empty output directory')
 a=p.parse_args();m=read(a.manifest);pieces=[]
 for part in m['payload_parts']:
  b=(a.manifest.parent/part['file']).read_bytes()
  assert len(b)==part['chars'] and sha(b)==part['sha256'],part['file'];pieces.append(b)
 zipped=base64.b64decode(b''.join(pieces),validate=True);assert sha(zipped)==m['gzip_sha256']
 raw=gzip.decompress(zipped);assert sha(raw)==m['raw_sha256'];data=json.loads(raw)
 assert data['format']=='mf-anchor-parity-v1'
 L={};G={};B={};fields=set()
 for l,h in data['local_base_sha256'].items():
  L[l]=read(a.lesson_dir/(l+'.json'));assert canonical(L[l])==h,('local changed',l)
 for name,h in data['global_base_sha256'].items():
  G[name]=read(a.global_dir/(name+'.json'));assert canonical(G[name])==h,('global changed',name)
 for l,h in data['source_after_prepared_body_hashes'].items():
  B[l]=read(a.body_dir/(l+'.json'));assert canonical(B[l])==h,('prepared source changed',l)
 for r in data['payload_records']:
  l=r['lesson'];name=r['layer'];id=r['id'];anchor=r['anchor'];s=r['sec'];q=r['paragraph']
  assert anchor in B[l]['sec'][s][1].split('\n')[q] and sum(z[1].count(anchor) for z in B[l]['sec'])==1,('anchor changed',id)
  for layer,doc,ops in [('ls',L[l],r['local']),(name,G[name],r['global'])]:
   for o in ops:
    path=o['path'];parent=at(doc,path[:-1]);k=path[-1]
    guard=(layer,l if layer=='ls' else '',tuple(path));assert guard not in fields,guard;fields.add(guard)
    assert parent['id']==id and parent['lessonKey']==l and (k in parent)==o['old_present'] and parent.get(k)==o['old'],('old field changed',id,k)
    assert k in ('highlightAnchor','secIndex','secTitle')
    parent[k]=o['new']
  local=next(x for x in L[l]['mf'] if x['id']==id)
  global_=next(x for v in G[name]['items'].values() for x in v if x['id']==id)
  for x in [local,global_]:assert x['highlightAnchor']==anchor and x['secIndex']==s
 assert len(fields)==m['simulated_fields_applied']
 dest=a.output_dir
 assert not dest.exists() or (dest.is_dir() and not any(dest.iterdir())), 'output must be new/empty'
 dest.mkdir(parents=True,exist_ok=True)
 for sub,docs in [('ls',L),('global',G)]:
  folder=dest/sub;folder.mkdir()
  for name,obj in docs.items():(folder/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
 print(json.dumps({'verified_items':len(data['payload_records']),'fields_applied':len(fields),'local_files':len(L),'global_files':len(G),'published':False},ensure_ascii=False))
if __name__=='__main__':main()
