#!/usr/bin/env python3
"""Guarded exact replacements for duplicate vocative and punctuation in original lesson snapshots."""
import argparse, hashlib, json
from pathlib import Path

def get(obj,path):
    for key in path: obj=obj[key]
    return obj

def utf16_index(s,idx):
    raw=s.encode('utf-16-le')
    if idx*2>len(raw): raise ValueError("offset outside field")
    return len(raw[:idx*2].decode('utf-16-le'))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--manifest',required=True);p.add_argument('--l',required=True);p.add_argument('--ls',required=True);p.add_argument('--output',required=True)
    p.add_argument('--only',nargs='*',help='Test explicit layer:lesson keys')
    a=p.parse_args();manifest=Path(a.manifest);m=json.loads(manifest.read_bytes());assert m['schema']=='punct-ya-exact-v1'
    roots={'l':Path(a.l).resolve(),'ls':Path(a.ls).resolve()};out=Path(a.output).resolve()
    assert all(out!=x and out not in x.parents and x not in out.parents for x in roots.values())
    records={}
    for f in m['parts']:
        raw=(manifest.parent/f['file']).read_bytes();assert hashlib.sha256(raw).hexdigest()==f['sha256'];r=json.loads(raw);assert not records.keys()&r.keys();records.update(r)
    assert len(records)==m['docs']
    keys=a.only or list(records);assert len(keys)==len(set(keys))
    pending={};count=0
    for key in keys:
        layer,l=key.split(':');assert layer in roots and l.startswith('L') and l[1:].isdigit()
        raw=(roots[layer]/(l+'.json')).read_bytes()
        sha=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        record=records[key];assert sha==record['blob_sha'],key+' stale blob'
        j=json.loads(raw)
        for f in record['fields']:
            path=f['path'];old=get(j,path);assert isinstance(old,str)
            edits=[]
            for c in f['changes']:
                i=utf16_index(old,c['offset_utf16']);assert old[i:i+len(c['old'])]==c['old'],(key,path,i)
                e=i+len(c['old']);assert old[:i].endswith(c['left']) and old[e:].startswith(c['right']),(key,path)
                edits.append((i,e,c['new']));count+=1
            edits.sort();assert all(edits[i-1][1]<=edits[i][0] for i in range(1,len(edits)))
            for i,e,v in reversed(edits): old=old[:i]+v+old[e:]
            get(j,path[:-1])[path[-1]]=old
        pending[key]=j
    if not a.only:assert count==m['occurrences']
    for key,j in pending.items():
        layer,l=key.split(':');p=out/layer/(l+'.json');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(j,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    print(json.dumps({'documents':len(pending),'occurrences':count,'site_applied':False}))
if __name__=='__main__':main()
