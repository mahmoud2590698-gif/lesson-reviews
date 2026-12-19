#!/usr/bin/env python3
"""Apply stage44 card anchors to new local output files, never production.
Input must be the previously reviewed body-patched copies, before other card edits.
"""
import argparse,base64,gzip,hashlib,json
from pathlib import Path
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(obj):return sha(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--manifest',type=Path,required=True);parser.add_argument('--body-dir',type=Path,required=True);parser.add_argument('--output-dir',type=Path,required=True)
 a=parser.parse_args();m=read(a.manifest);parts=[]
 for p in m['payload_parts']:
  b=(a.manifest.parent/p['file']).read_bytes();assert len(b)==p['chars'] and sha(b)==p['sha256'];parts.append(b)
 z=base64.b64decode(b''.join(parts),validate=True);assert sha(z)==m['gzip_sha256'];raw=gzip.decompress(z);assert sha(raw)==m['raw_sha256']
 data=json.loads(raw);assert data['format']=='card-anchor-parity-v1';docs={}
 for l,h in data['source_after_prepared_body_hashes'].items():
  j=read(a.body_dir/(l+'.json'));assert canon(j)==h,('snapshot differs',l);docs[l]=j
 fields=set();cards=set()
 for x in data['cards']:
  l=x['lesson'];i=x['card_index'];j=docs[l];c=j['cards'][i];a0=x['literal_anchor'];s=x['sec'];p=x['p']
  assert canon(c)==x['old_card_sha256'] and (l,i) not in cards;cards.add((l,i))
  assert a0 in j['sec'][s][1].split('\n')[p] and sum(z[1].count(a0) for z in j['sec'])==1
  q,h,status=c['q'],c['h'],c['status']
  for o in x['operations']:
   key=o['path'][-1];assert o['path']==['cards',i,key] and key in ['a','sec','p'] and (l,i,key) not in fields
   assert (key in c)==o['old_present'] and c.get(key)==o['old'];fields.add((l,i,key));c[key]=o['new']
  assert c['q']==q and c['h']==h and c['status']==status and c['a']==a0 and (c['sec'],c['p'])==(s,p)
 assert len(fields)==m['simulated_fields']
 assert not a.output_dir.exists() or (a.output_dir.is_dir() and not any(a.output_dir.iterdir()))
 a.output_dir.mkdir(parents=True,exist_ok=True)
 for l,j in docs.items():(a.output_dir/(l+'.json')).write_text(json.dumps(j,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
 print(json.dumps({'cards':len(cards),'fields':len(fields),'lessons':len(docs),'site_applied':False}))
if __name__=='__main__':main()
