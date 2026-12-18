"""Offline handoff replay, no model calls. Existing J03 images are concept art."""
import base64, sys, zipfile
from pathlib import Path
import studio

def main(target):
    project=Path(target).resolve()
    sample=studio.BASE/'sample'
    def go(*args):
        return studio.run(studio.parser().parse_args([str(project),*map(str,args)]))
    def opened(inp, i):
        context=studio.read(inp/'context.json')
        item=context['materials'][i]
        data=studio.check(inp,item).read_bytes()
        if not data.startswith(b'\x89PNG'):raise ValueError('PNG expected')
        return data
    go('init','--title','J03 交接回放','--brief',sample/'brief.md','--use','pitch',
       '--deliver','离线单页','--accept','看清墨线和投影的区别')
    qty=project/'demo_qty.json'
    studio.write(qty,{'proposal':1})
    go('plan','custom','--qty',qty,'--basis','演练仅交一份单页提案')
    go('decide','confirmed','--by','user','--scope','仅文字母题','--value','把一张平面穿成立体','--basis','演练委托')
    go('start','V1','--job','回放已有构想')
    go('finish','r0001','--use','explore','--internal',sample/'figure.png','--note','衣摆落影，墨线无影。红色仍可变。')
    go('decide','recommendation','--by','V1','--scope','用色','--value','朱红','--basis','历史方案','--on','a0001')
    v2=Path(go('start','V2','--job','判断投影是否能被读出','--take','a0001'))
    assert opened(v2,0)==(sample/'figure.png').read_bytes()
    go('finish','r0002','--use','explore','--internal',sample/'shadow.png','--note','近景保留衣摆下面一条实影。待样衣核色。')
    v5=Path(go('start','V5','--job','比较细节和全景，编排成一页','--take','a0002','a0001'))
    x,y=[base64.b64encode(opened(v5,i)).decode() for i in (0,1)]
    html=f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>J03 · 把一张平面穿成立体</title>
<style>body{{margin:5vw auto;width:90%;max-width:1100px;background:#faf8f2;color:#222;font:18px/1.7 system-ui}}
main{{display:grid;grid-template-columns:1fr 1.88fr;gap:1rem}}img{{width:100%;display:block}}
h1{{font-size:clamp(29px,5vw,64px);line-height:1.2}}small{{color:#56534a}}@media(max-width:680px){{main{{display:block}}}}</style>
<small>J03　/　象牙白宽松衬衫　　方向小样</small><h1>把一张平面穿成立体</h1>
<main><div><img src="data:image/png;base64,{x}" alt="衣摆下的投影与红纸上的黑色墨迹"><p>先看衣摆下面那道影子。</p></div>
<div><img src="data:image/png;base64,{y}" alt="真人上身穿象牙白衬衫，双腿由纸上墨线画成"><p>墨线贴着纸走。她一撑起身体，衬衫就离开了纸面。</p></div></main>
<p>建议先试拍衣摆。让侧光刚好照出布料与纸之间的距离，再把手绘裤线接上去。</p>
<small>AI 创意示意，仅供提案。商品结构和颜色待实物核对。</small></html>"""
    dest=v5.parent/'output'/'J03.html'
    dest.write_text(html,encoding='utf8')
    memo=dest.with_name('internal.md')
    memo.write_text('演练内部记录，非正式客户文件。',encoding='utf8')
    go('finish','r0003','--use','pitch','--client',dest,'--internal',memo,'--note','演练，仅客户方向小样',
       '--review','回放程序只核对图像字节与文件组成；没有人看过版面')
    works=project/'demo_works.json'
    studio.write(works,[dict(module='proposal',asset='a0003',label='J03 方向小样')])
    z=go('export','a0003','--works',works,'--zip')
    out=project/'exports'/'e0001'
    assert sorted(x.name for x in out.iterdir())==['J03.html','交付清单.txt'] and (out/'J03.html').read_bytes()==dest.read_bytes()
    with zipfile.ZipFile(project/'exports'/'e0001.zip') as f:
        assert sorted(f.namelist())==['J03.html','交付清单.txt'] and f.read('J03.html')==dest.read_bytes()
    print(go('verify'))
    print('演练样张',dest)
    print(z)
if __name__=='__main__':
    import paths,uuid
    loc=paths.current()
    studio.ensure(loc.root is not None,loc.problem)
    main(sys.argv[1] if len(sys.argv)>1 else str(loc.root/uuid.uuid4().hex[:12]))
