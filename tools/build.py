"""python tools/build.py [check|sync|build|pdf]. No dependencies unless rendering PDF."""
import csv, io, json, re, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import quality
from delivery import CAT
version=(ROOT/'VERSION').read_text(encoding='ascii').strip()
MANUAL=ROOT/'docs/架构.md'
OUT=ROOT/'阅读版'
BOOKS={'全阶段产品与架构设计':(1,43),'三位专家交付验收手册':(10,20),'1.0技术落地与放行标准':(21,27)}
rules=json.loads((ROOT/'rules.json').read_text(encoding='utf8'))
conditions=quality.OPTIONAL
cases=json.loads((ROOT/'evals/cases.json').read_text(encoding='utf8'))
def require(ok,message):
    if not ok:raise ValueError(message)
def sections(s):
    return [a.strip() for a in re.split(r'^## [0-9]+　',s,flags=re.M)[1:]]
def synced(source=None):
    s=source if source is not None else MANUAL.read_text(encoding='utf8')
    require(len(rules)==len(quality.RULES)==45 and len(cases)==12,'条款或案例数量变更，请复核版本')
    require([x[1] for x in rules if x[0].startswith('M')]==list(CAT['modules']),'模块映射变化')
    preset=['pitch','essential','standard','campaign','ecommerce']
    modules=[[m['name']+' / '+m['unit'],*[str(CAT['presets'][key]['qty'][k]) for key in preset],m['accept']] for k,m in CAT['modules'].items()]
    tables={5:modules,37:cases}
    for n,prefix in [(12,'S'),(13,'U'),(14,'V1-'),(15,'V2-'),(16,'V5-'),(18,'M')]:
        tables[n]=[([x[0]]+x[2:] if prefix=='M' else x) for x in rules if x[0].startswith(prefix)]
    chunks=re.split(r'(?=^## [0-9]+　)',s,flags=re.M)
    require(len(chunks)==44,'章节结构变化，请复核分册范围')
    for n,rows in tables.items():
        lines=chunks[n].splitlines(keepends=True)
        i=next(i for i,l in enumerate(lines) if l.startswith('|---'))+1
        j=i
        while j<len(lines) and lines[j].startswith('|'):j+=1
        require(rows and all(len(x)==lines[i-1].count('|')-1 and all('|' not in c and '\n' not in c for c in x) for x in rows),'表格列数不符')
        lines[i:j]=['| '+'|'.join(x)+' |\n' for x in rows]
        chunks[n]=''.join(lines)
    return ''.join(chunks)
def outputs():
    doc=synced()
    chapters=sections(doc)
    out={}
    for name,(a,b) in BOOKS.items():
        body='\n\n'.join(f'## {i:02}　{v}' for i,v in enumerate(chapters[a-1:b],1))
        if a!=1:body=body.replace('第 03 章','总册第 03 章')
        out[name+'.md']=f'# Harness R2 ｜ {name}　·　{version}\n\n{body}\n'.encode()
    buf=io.StringIO(newline='')
    writer=csv.writer(buf)
    writer.writerow(['条款','操作或适用对象','通过标准','失败示例'])
    writer.writerows(rules)
    out['验收条款.csv']=buf.getvalue().encode('utf-8-sig')
    html=(ROOT/'tools/card.template.html').read_text(encoding='utf8')
    for token,value in [('RULES',rules),('CONDITIONS',conditions),('EMPTY',quality.EMPTY_FACT)]:
        html=html.replace('@@'+token+'@@',json.dumps(value,ensure_ascii=False).replace('<',r'\u003c'))
    out['离线验收表.html']=html.replace('@@VERSION@@',version).encode()
    return out
def main(mode):
    require(re.fullmatch(r'\d+\.\d+\.\d+(?:-rc\.\d+)?',version),'VERSION 格式有误')
    require(mode in ('check','sync','build','pdf'),'check / sync / build / pdf')
    if mode=='sync':MANUAL.write_text(synced(),encoding='utf8')
    require(MANUAL.read_text(encoding='utf8')==synced(),'总册数据表已漂移，请检查来源并执行 python tools/build.py sync')
    files=outputs()
    if mode in ('build','pdf'):
        OUT.mkdir(exist_ok=True)
        for k,b in files.items():
            if k!='全阶段产品与架构设计.md':(OUT/k).write_bytes(b)
        if mode=='pdf':
            from tools.render import render
            render({name:sections(files[name+'.md'].decode()) for name in BOOKS},OUT,version)
    if mode=='check' and OUT.exists():
        for k,b in files.items():
            if k!='全阶段产品与架构设计.md':require((OUT/k).read_bytes()==b,'请重新生成 '+k)
    print(f'OK {version} / {len(rules)} rules / {len(cases)} cases / {len(BOOKS)} books')
if __name__=='__main__':main(sys.argv[1] if len(sys.argv)>1 else 'check')
