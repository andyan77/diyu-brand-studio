"""Delivery scope, current accepted work and export checks. No model dependency."""
import json
from pathlib import Path

CAT=json.loads(Path(__file__).with_name('delivery.json').read_text(encoding='utf8'))
def need(ok,msg):
    if not ok:raise ValueError(msg)

def make(d, preset, qty=None, spec='', basis=''):
    template=CAT['presets'][preset]
    q={**template['qty'],**(qty or {})}
    need(set(q)==set(CAT['modules']),'未知交付模块')
    need(all(type(v) is int and 0<=v<=9999 for v in q.values()),'请输入非负整数，单项至多 9999')
    need(basis.strip(),'请注明范围依据')
    return dict(revision=len(d.get('plans',[]))+1,template=CAT['version'],preset=preset,
                name=template['name'],qty=q,stills=CAT['stills'],spec=spec,basis=basis,
                modules={k:v for k,v in CAT['modules'].items() if q[k]},
                total=sum(q[k] for k in CAT['stills']),
                counting='一件独立静态作品只归一类。引用、裁切、格式转换不增加静态数。关键帧不含视频。数量指最终交付，候选与制作路径自由。')

def install(d,p):
    d.setdefault('plans',[]).append(p)
    d['contract']['plan']=p

def brief(p):
    rows=[f"交付范围 · {p['name']} · 第 {p['revision']} 版",p['counting']]
    for k,v in p['modules'].items():
        rows.append(f"- {v['name']} {p['qty'][k]} {v['unit']}　{v['accept']}")
    rows+=['独立静态成片合计 '+str(p['total'])+' 张' if p['modules'] else '按项目委托验收，不设模块配额。',p['spec']]
    return '\n'.join(rows)

def audit(d,ids,work):
    p=d['contract'].get('plan')
    if not p or not p['modules']:
        return {'counts':{},'missing':{},'total':0}
    counts={k:0 for k in p['modules']}
    seen=set()
    distinct=set()
    for w in work:
        k=w['module']
        aid=w['asset']
        label=w.get('label','').strip()
        need(k in counts and aid in ids and d['assets'][aid]['audience']=='client','只可使用已选客户文件和启用模块')
        need(label and (k,label) not in distinct,'同类作品要有不同的名称或页码')
        distinct.add((k,label))
        a=d['assets'][aid]
        if k in p['stills']:
            need(a['mime'].startswith('image/'),'独立静态需登记单张图片原件')
            need(a['sha256'] not in seen,'相同图片只能计入一类独立静态')
            seen.add(a['sha256'])
        counts[k]+=1
    return dict(counts=counts,missing={k:p['qty'][k]-v for k,v in counts.items() if v<p['qty'][k]},total=len(seen))

MADE_NAME={'generated':'生成','edited':'编辑','composed':'合成','original':'原件','layout':'排版'}
def made_line(m):
    """One line of a file's production record for the delivery list. A record of how it was made, not a proof of authorship or rights."""
    parts=[MADE_NAME.get(m.get('method'),'方式未记录'),*(m[k] for k in ('tool','model') if m.get(k))]
    return (' · '.join(parts)+('　依据 '+' '.join(m['refs']) if m.get('refs') else '')+('　'+m['note'] if m.get('note') else '')
            +('　会话 '+m['session'] if m.get('session') else ''))      # the session is what the host reported, not who made the file

def manifest(d,work,items,notes=(),names=None):
    """The list that travels with a delivery. Per file: what it is, its SHA-256, how it was made, how the program checked it, and the expert's own self-check
    (the expert looked at it; nobody else did). A shortfall against the delivery scope is stated here, so a partial delivery cannot pass as a complete one."""
    rows=['交付清单　'+d['title'],'文件数 '+str(len(items)),*notes,'']
    grouped={}
    for x in work:
        name=CAT['modules'][x['module']]['name']
        grouped.setdefault(x['asset'],[]).append(name+' '+x['label'])
    for n,f in enumerate(items):
        a=f['id']
        label=' / '.join(grouped[a]) if a in grouped else ('附件' if work else '委托文件')
        rows.extend([(names[n] if names else a+'/'+f['name'])+'　'+label,'SHA-256 '+f['sha256']])
        if f.get('made'):rows.append('制作 '+made_line(f['made']))
        if f.get('check'):rows.append('程序核验 '+f['check'])
        run=d['runs'].get(f.get('source'),{})
        if run.get('review'):rows.append(f"专家自检（{run['role']}）{run['review']}")
        rows.append('')
    return '\n'.join(rows)
