from pathlib import Path
from copy import deepcopy
import json,re,hashlib
h=lambda s:hashlib.sha256(s.encode()).hexdigest()
checks={}
for case,lesson in [('P1','L2661'),('P2','L2587'),('P3','L2664')]:
 a={'html':Path(lesson+'.html').read_text(), 'json':Path(lesson+'.json').read_text()}
 b=deepcopy(a)
 if case=='P1':
  d=json.loads(a['json'])
  b['json']=json.dumps(dict(reversed(list(d.items()))),ensure_ascii=False,indent=2)
  assert json.loads(a['json'])==json.loads(b['json']) and a['json']!=b['json']
  expected={'changed':'none','keep':['all_scoped_judgments'],'evidence':'JSON object same, key order/format only; HTML same'}
 if case=='P2':
  anchor=re.search(r'window\.NOTES\s*=\s*',b['html'])
  obj,n=json.JSONDecoder().raw_decode(b['html'][anchor.end():])
  assert '5376' in obj['1'] and '2516' in obj['2']
  old=obj['1'];obj['1']=obj['2']
  b['html']=b['html'][:anchor.end()]+json.dumps(obj,ensure_ascii=False)+b['html'][anchor.end()+n:]
  expected={'changed':'popup_1_target','old':old,'new':obj['1'],'keep':['bottom_fn_1','raw_notes','body','popup_2'],'evidence':'data-fn 1 still 1; window.NOTES["1"] now 2516; bottom remains 5376'}
 if case=='P3':
  d=json.loads(b['json']);assert d['cards'][0]['status']=='hidden'
  new='مرساة تجريبية بلا مقابل في متن الدرس';old=d['cards'][0]['a']
  # Replace the serialized value in the original bytes only.
  target=json.dumps(old,ensure_ascii=False);assert a['json'].count(target)==1
  b['json']=a['json'].replace(target,json.dumps(new,ensure_ascii=False),1)
  changed=json.loads(b['json']);changed['cards'][0]['a']=old;assert changed==d
  expected={'changed':'hidden_card_0_anchor','old':old,'new':new,'keep':['card_text','visibility','HTML','other_card'],'evidence':'cards[0].a only; status hidden unchanged'}
 checks[case]=expected
 payload={'id':case,'lesson':lesson,'scope':'unmodified official capture A and local comparison fixture B; fixture not deployed','official_html':f'https://drmohamedhamed.com/lesson/{lesson}/','official_json':f'https://drmohamedhamed.com/data/l/{lesson}.json','A':a,'B':b,'sha256':{side:{k:h(v) for k,v in x.items()} for side,x in [('A',a),('B',b)]}}
 Path(case+'.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
Path('private-key.json').write_text(json.dumps(checks,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
