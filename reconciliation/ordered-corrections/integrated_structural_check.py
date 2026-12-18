import json,collections,copy
from pathlib import Path
from apply_structural import digest,at,put
F=['verified-closeout-compact.json','structural-closeout-second-compact.json','structural-closeout-stage3-compact.json','compound-structural-closeout.json','structural-closeout-stage5.json','structural-closeout-stage6-7-compact.json','structural-closeout-stage8-dispositions.json','structural-closeout-stage9-10-compact.json','structural-closeout-stage11-14-compact.json','structural-closeout-stage15-compact.json','structural-closeout-stage16-17-compact.json','structural-closeout-stage18-notes.json']+[f'structural-closeout-stage{i}.json' for i in range(19,25)]+['structural-closeout-stage26.json']+[f'structural-closeout-stage{i}.json' for i in range(28,37)]+['structural-closeout-stage38.json','structural-closeout-stage42.json']
files={};original={};hashes={};ops=collections.defaultdict(list);issues=[]
def getkey(l,layer):return (layer,'*' if layer in ['mukhtasar_fawaid','lamha_fawaid'] else l)
def getdoc(key):
 if key not in original:
  layer,l=key
  path=('live/'+l+'.json' if layer=='l' else 'current-ls/'+l+'.json' if layer=='ls' else 'globals/'+layer+'.json')
  original[key]=json.load(open(path));hashes[key]=digest(original[key])
 return original[key]
def add(l,layer,o,label,base=None):
 key=getkey(l,layer);doc=getdoc(key)
 if base is not None and base!=hashes[key]:issues.append({'label':label,'key':key,'reason':'baseline hash changed'})
 p=o['path'];parent=at(doc,p[:-1]);old=parent.get(p[-1]) if isinstance(parent,dict) else parent[p[-1]]
 if old!=o['old']:issues.append({'label':label,'key':key,'path':p,'reason':'value does not match original'})
 ops[(key,tuple(p))].append((label,o))
for f in F:
 d=json.load(open(f))
 for r in d['rows']:
  for p in r.get('operations',[]):
   for o in p.get('operations',[]):add(p['lesson'],p.get('data_layer','l'),o,r['original_row'],p.get('base_sha256'))
 for c in d.get('companions_for_already_closed',[]):
  p=c['operation']
  for o in p['operations']:add(p['lesson'],p['data_layer'],o,c['original_row'],p.get('base_sha256'))
# Add validated parity and bulk patches
for z in json.load(open('structural-stage37-mf-anchor-parity.json'))['items']:
 for layer,field,base in [('ls','local_operations',z['local_base_sha256']),(z['global_data_layer'],'global_operations',z['global_base_sha256'])]:
  for o in z[field]:add(z['lesson'],layer,o,z['item_id'],base)
for z in json.load(open('structural-stage40-bulk-mf-guarded.json'))['payload_records']:
 for layer,field in [('ls','local'),(z['layer'],'global')]:
  for o in z[field]:add(z['lesson'],layer,o,z['id'])
integrity=json.load(open('structural-closeout-stage23-integrity.json'))
for p in integrity['combined_operations']:
 for o in p['operations']:
  k=(getkey(p['lesson'],p['data_layer']),tuple(o['path']))
  ops[k]=[('combined_L1607',o)]
conflicts=[]
for (key,p),vs in ops.items():
 if len({json.dumps(o['new'],ensure_ascii=False,sort_keys=True) for label,o in vs})>1:conflicts.append({'key':key,'path':p,'labels':[label for label,o in vs]})
# Never apply conflicting or stale paths in this dry run.
badkeys={(tuple(x['key']),tuple(x.get('path',[]))) for x in issues if 'path' in x}|{(tuple(x['key']),tuple(x['path'])) for x in conflicts}
for (key,path),vs in ops.items():
 if (key,path) in badkeys:continue
 if key not in files:files[key]=copy.deepcopy(original[key])
 put(files[key],list(path),vs[-1][1]['new'])
invalid=[]
for z in json.load(open('structural-stage40-bulk-mf-guarded.json'))['payload_records']:
 l=z['lesson'];j=files.get(('l',l),original.get(('l',l)))
 if j is None:j=getdoc(('l',l))
 a=z['anchor'];s=z['sec'];q=z['paragraph']
 if sum(x[1].count(a) for x in j['sec'])!=1 or a not in j['sec'][s][1].split('\n')[q]:invalid.append({'item_id':z['id'],'lesson':l,'anchor':a})
summary={'direct_unique_fields':len(ops),'baseline_issues':len(issues),'overlap_conflicts':len(conflicts),'bulk_anchor_invalid_after_all_stages':len(invalid),'bulk_items_checked':1628,'files_simulated':len(files),'site_applied':False}
Path('integrated-structural-check-stage42.json').write_text(json.dumps({'summary':summary,'baseline_issues':issues,'conflicts':conflicts,'invalid_bulk_anchors':invalid},ensure_ascii=False,separators=(',',':')))
print(summary,'first issues',issues[:4],'conflicts',conflicts[:3],'invalid',invalid[:3])
