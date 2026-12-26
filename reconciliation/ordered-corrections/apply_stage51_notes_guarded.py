#!/usr/bin/env python3
"""Apply verified note anchors to a separate staged lesson directory. No production writes."""
import argparse,base64,gzip,hashlib,json,copy,re
from pathlib import Path
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--manifest',required=True);p.add_argument('--input',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 manifest=Path(a.manifest);m=json.loads(manifest.read_text());src=Path(a.input);dst=Path(a.output)
 if src.resolve()==dst.resolve():raise ValueError('Must use separate output directory')
 if m['schema']!='note-anchor-guarded-v2':raise ValueError('schema')
 ps=[]
 for z in m['parts']:
  data=(manifest.parent/z['file']).read_bytes();assert hashlib.sha256(data).hexdigest()==z['sha256'];ps.append(data)
 raw=gzip.decompress(base64.b64decode(b''.join(ps),validate=True));assert hashlib.sha256(raw).hexdigest()==m['payload_sha256'];records=json.loads(raw)
 output={};count=0
 for l,r in records.items():
  assert l.startswith('L') and l[1:].isdigit()
  j=json.loads((src/(l+'.json')).read_text());assert digest(j['sec'])==r['body'],l
  v=copy.deepcopy(j);seen=set()
  for i,h,s,p,anchor in r['notes']:
   assert i not in seen and digest(j['notes'][i])==h,(l,i);seen.add(i)
   assert anchor in j['sec'][s][1].split('\n')[p] and sum(x[1].count(anchor) for x in j['sec'])==1,(l,i)
   assert j['notes'][i][1]!=anchor
   if not (anchor.startswith('﴿') and anchor.endswith('﴾')):
    assert any(anchor in q for q in re.findall(r'﴿[^﴾]+﴾',j['sec'][s][1].split('\n')[p]))
   v['notes'][i][1]=anchor;count+=1
  assert all(v[k]==j[k] for k in j if k!='notes') and all(x[0]==y[0] for x,y in zip(v['notes'],j['notes']))
  output[l]=v
 assert len(output)==m['lessons'] and count==m['notes'];dst.mkdir(parents=True,exist_ok=True)
 for l,v in output.items():(dst/(l+'.json')).write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')))
 print(json.dumps({'notes':count,'lessons':len(output),'site_applied':False}))
if __name__=='__main__':main()
