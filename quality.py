"""Local file verification, production records and the self-check clauses. No external services, no approval states."""
import base64, hashlib, importlib, io, json, math, re, zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
import paths
from delivery import need

RULES={r[0].split()[0]:r for r in json.loads(Path(__file__).with_name('rules.json').read_text(encoding='utf8'))}
OPTIONAL={'V1-04':'多方向','V1-05':'需推荐或决策','V1-06':'延展或制作','V2-04':'有人物或搭配','V2-05':'系列','V5-05':'有文字'}
EMPTY_FACT=('','漂亮','好','合格','已通过','通过','已回看','OK')      # what the offline review sheet refuses as an observation
def sha(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def now():return datetime.now(timezone.utc).isoformat()
def text(x):return x.strip() if isinstance(x,str) else ''
def required(x,*keys):
    for k in keys:need(text(x.get(k)),f'请补充 {k}')
def image_facts(source,kind):
    """What the file itself says: format, size, mode, colour profile and resolution. Absent means undeclared, never assumed."""
    try:from PIL import Image
    except ImportError:raise ValueError('图片解码需要 Pillow，请在应用环境安装 requirements.txt。'+paths.python_hint())
    try:
        with Image.open(source) as im:
            need(im.format==kind,'图片内容与类型不符')
            im.load()
            icc=im.info.get('icc_profile')
            dpi=im.info.get('dpi')
            return dict(format=im.format,width=im.width,height=im.height,mode=im.mode,icc=icc_name(icc) if icc else None,
                        srgb=('srgb' in im.info) or None,dpi=min(dpi) if dpi and min(dpi)>0 else None)     # as stored, not rounded: PNG keeps whole pixels per metre, so 300 dpi comes back as 299.9994
    except Exception as e:
        broken=image_decode_error()         # a valid image fails the same way under an interpreter that lacks its codec: say so, and which interpreter to use
        raise ValueError('图片无法核实 '+str(e)+(f'；当前解释器本身无法解码图片（{broken}）。'+paths.python_hint() if broken else '')) from e

def icc_name(profile):
    """Description of an embedded ICC profile ('' when unreadable but present)."""
    try:
        from PIL import ImageCms
        return ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(profile))).strip() or '（无描述）'
    except Exception:return '（无法解析）'

def describe(f):
    color=f['icc'] and 'ICC '+f['icc'] or ('PNG 声明 sRGB' if f['srgb'] else 'ICC 未声明')
    return f"{f['format']} {f['width']}×{f['height']} {f['mode']}，{color}"+(f"，{round(f['dpi'],2):g} dpi" if f['dpi'] else '')

def image_check(source,kind):return describe(image_facts(source,kind))

SPEC_KEYS={'format','width','height','ratio','min_dpi','mode','color','pages'}    # an asset's own deliverable spec: only what is stated is checked
IMAGE_SPEC=SPEC_KEYS-{'pages'}     # what each kind of file can show; a stated item the file kind cannot be checked for is an error, never a silent pass
PDF_SPEC={'pages'}
DPI_HALF_STEP=0.0254/2             # PNG alone stores whole pixels per metre, 0.0254 dpi per step: a nominal value is off by at most half a step. The next lower step (299.974 for 300) still fails. Other formats are exact
ALIAS={'JPG':'JPEG'}
def as_list(v):return v if isinstance(v,list) else [v]

NUMBER=re.compile(r'[0-9]+(?:\.[0-9]+)?')
def ratio_of(v):
    """A stated ratio as a finite positive number. As text: 'W:H' or a plain decimal, written with digits only (no sign, no exponent). As a JSON number: its value, so 7.5e-1
    and 0.75 are the same number. Booleans, nan, inf and anything else are not ratios."""
    if isinstance(v,bool):return None
    if isinstance(v,(int,float)):r=float(v)
    elif isinstance(v,str):
        parts=[x.strip() for x in v.replace('：',':').split(':')]
        if len(parts)>2 or not all(NUMBER.fullmatch(x) for x in parts):return None
        nums=[float(x) for x in parts]
        if not all(math.isfinite(n) and n>0 for n in nums):return None
        r=nums[0]/nums[1] if len(nums)==2 else nums[0]
    else:return None
    return r if math.isfinite(r) and r>0 else None

def spec_problem(spec):
    """Why a stated spec cannot be evaluated at all (unknown item, impossible value), or ''. Such a spec is an error, not a pass."""
    if not isinstance(spec,dict):return '规格须是对象'
    if set(spec)-SPEC_KEYS:return f'规格只能含 {sorted(SPEC_KEYS)}'
    for k in ('width','height','pages'):
        if k in spec and not (isinstance(spec[k],int) and not isinstance(spec[k],bool) and spec[k]>0):return f'规格 {k} 须是正整数'
    if 'min_dpi' in spec and not (isinstance(spec['min_dpi'],(int,float)) and not isinstance(spec['min_dpi'],bool) and math.isfinite(spec['min_dpi']) and spec['min_dpi']>0):
        return '规格 min_dpi 须是正数'
    if 'ratio' in spec and ratio_of(spec['ratio']) is None:return f"画幅比例写法应为 3:4 或正数小数：{spec['ratio']}"
    for k in ('format','mode'):
        if k in spec and not all(isinstance(x,str) and x.strip() for x in as_list(spec[k])):return f'规格 {k} 须是文字或文字列表'
    if 'color' in spec and not (isinstance(spec['color'],str) and spec['color'].strip()):return '规格 color 须是文字'
    return ''

def spec_check(f,spec):
    """Problems of one image against the spec stated for it. A stated item that the file cannot show is a problem, not a pass:
    no colour profile is 'unknown', never 'sRGB'. Items not stated are not checked."""
    bad=[]
    if 'format' in spec and f['format'] not in [ALIAS.get(str(x).upper(),str(x).upper()) for x in as_list(spec['format'])]:
        bad.append(f"格式 {f['format']}，要求 {spec['format']}")
    for k in ('width','height'):
        if k in spec and f[k]!=spec[k]:bad.append(f"{'宽' if k=='width' else '高'} {f[k]} 像素，要求 {spec[k]}")
    if 'ratio' in spec:
        want=ratio_of(spec['ratio'])
        got=f['width']/f['height']
        if abs(got-want)/want>0.01:bad.append(f"画幅 {f['width']}:{f['height']}（{got:.3f}），要求 {spec['ratio']}（{want:.3f}，容差 1%）")
    if 'min_dpi' in spec:
        if not f['dpi']:bad.append(f"无法确认分辨率：文件未声明 dpi，要求不低于 {spec['min_dpi']}")
        elif f['dpi']+(DPI_HALF_STEP+1e-9 if f['format']=='PNG' else 0)<spec['min_dpi']:bad.append(f"分辨率 {round(f['dpi'],2):g} dpi，要求不低于 {spec['min_dpi']}")
    if 'mode' in spec and f['mode'] not in [str(x) for x in as_list(spec['mode'])]:bad.append(f"色彩模式 {f['mode']}，要求 {spec['mode']}")
    if 'color' in spec:
        want=str(spec['color'])
        if f['icc'] is None and not (f['srgb'] and want.lower()=='srgb'):bad.append(f'无法确认色彩空间：文件没有声明色彩配置，不能当作 {want}')
        elif f['icc'] is not None and want.lower() not in f['icc'].lower():bad.append(f"色彩配置为 {f['icc']}，要求 {want}")
    return bad

FORMATS={'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.webp':'WEBP','.gif':'GIF'}   # every image kind the checks accept, files and embedded alike

SAMPLES={     # one 1×1 image of every kind in FORMATS, already encoded: the checks only decode, so a missing encoder is no reason to refuse
    'PNG':'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGM4IacBAALAAQ/aQIG5AAAAAElFTkSuQmCC',
    'JPEG':'/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDkaKKK8o/Sz//Z',
    'WEBP':'UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAdQjyIXpf+BiOh/AAA=',
    'GIF':'R0lGODdhAQABAIEAAMgeKAAAAAAAAAAAACwAAAAAAQABAAAIBAABBAQAOw==',
}

def image_decode_error():
    """None when this interpreter decodes a sample of every image kind the checks accept, else why not.
    Importing the PIL package proves nothing: a codec that is missing or built for another interpreter fails only when an image is decoded."""
    try:from PIL import Image
    except ImportError as e:return f'Pillow 不可用（{e}）'
    for kind,data in SAMPLES.items():
        try:
            with Image.open(io.BytesIO(base64.b64decode(data))) as im:
                need(im.format==kind,'格式不符');im.load()
        except Exception as e:return f'{kind} 无法解码（{type(e).__name__}: {e}）'
    return None

class Offline(HTMLParser):
    images=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='img':
            value=a.get('src') or ''
            m=re.fullmatch(r'data:image/(jpeg|png|webp|gif);base64,(.+)',value,re.I|re.S)
            need(m,'离线图片缺失或非内嵌，第 %d 行 %s'%(self.getpos()[0],value[:60]))
            image_check(io.BytesIO(base64.b64decode(m[2],validate=True)),m[1].upper())
            self.images+=1
        if tag!='img' and a.get('src') or a.get('srcset') or (tag=='link' and a.get('href')):
            raise ValueError('仅支持自包含 HTML，请检查第 %d 行资源'%self.getpos()[0])
def inspect_file(p,spec=None):
    ext=p.suffix.lower()
    spec=spec or {}
    need(not spec_problem(spec),spec_problem(spec))
    can=IMAGE_SPEC if ext in FORMATS else PDF_SPEC if ext=='.pdf' else set()
    need(not set(spec)-can,f"规格项 {'、'.join(sorted(set(spec)-can))} 不适用于 {ext or '该'} 文件，无法核对；请去掉，或改为能核对的文件类型")
    if ext in FORMATS:
        facts=image_facts(p,FORMATS[ext])
        bad=spec_check(facts,spec)
        need(not bad,'规格不符：'+'；'.join(bad))
        return describe(facts)+('；规格核对通过：'+'、'.join(spec) if spec else '')
    if ext in ('.html','.htm'):
        src=p.read_text(encoding='utf-8-sig')
        need(src.strip(),'页面为空')
        h=Offline();h.feed(src);h.close()
        return f'静态 HTML 内嵌 img 解码 {h.images} 张，脚本、CSS、版面须人工离线回看'
    if ext=='.pdf':return inspect_pdf(p,spec)
    if ext=='.zip':
        with zipfile.ZipFile(p) as z:need(z.namelist() and z.testzip() is None,'附件压缩包损坏')
        return '附件 CRC 通过，须人工核对全部成员'
    if ext in ('.txt','.md'):need(p.read_text(encoding='utf8').strip(),'文字为空')
    return '只检查原件与哈希，须人工打开并记录复核结果'

def pdf_lib():
    """PyMuPDF under its current name, else under the old one; None when neither is there."""
    for name in ('pymupdf','fitz'):
        try:
            m=importlib.import_module(name)
            if hasattr(m,'open') and hasattr(m,'Matrix'):return m
        except ImportError:pass
    return None

def pdf_error():
    """None when this interpreter can make and render a PDF page, else why not. Like image_decode_error, it asks the library to work, not just to import."""
    m=pdf_lib()
    if m is None:return 'PyMuPDF 不可用'
    try:
        doc=m.open();doc.new_page(width=72,height=72);data=doc.tobytes();doc.close()
        with m.open(stream=data,filetype='pdf') as r:
            need(len(r)==1,'页数不符');r[0].get_pixmap(matrix=m.Matrix(.4,.4))
    except Exception as e:return f'PDF 渲染不可用（{type(e).__name__}: {e}）'
    return None

def inspect_pdf(p,spec=None):
    """A PDF is accepted only after every page was actually rendered. Without PyMuPDF the check cannot be done, so the file is not accepted.
    Rendering is not quality: what is on the pages stays for a person to read."""
    m=pdf_lib()
    need(m,'无法核验 PDF：当前解释器没有 PyMuPDF，不能逐页渲染，该文件不予放行。请按 requirements.txt 安装。'+paths.python_hint())
    need(p.read_bytes()[:5]==b'%PDF-','PDF 文件头不符')
    try:doc=m.open(p)
    except Exception as e:raise ValueError(f'PDF 无法打开（文件损坏或不是有效 PDF）：{e}') from e
    with doc:
        need(not doc.needs_pass and not doc.metadata.get('encryption'),'PDF 已加密（含只设所有者密码、能无密码打开的），不予放行')
        need(not doc.is_repaired,'PDF 结构损坏，需要经过修复才能打开，不予放行')
        need(len(doc)>0,'PDF 没有页面')
        failed,blank,odd,sizes=[],[],[],{}
        for i,page in enumerate(doc,1):
            try:
                box=page.rect
                size=f'{box.width:.0f}×{box.height:.0f}pt'
                sizes[size]=sizes.get(size,0)+1
                if not 20<=min(box.width,box.height) or max(box.width,box.height)>14400:odd.append(i)
                pix=page.get_pixmap(matrix=m.Matrix(.5,.5),alpha=False)
                need(pix.width>0 and pix.height>0,'空图')
                if pix.is_unicolor:blank.append(i)
            except Exception:failed.append(i)
        pages=len(doc)
    need(not failed,f'第 {_pages(failed)} 页无法渲染，共 {pages} 页，不予放行')
    need(len(blank)<pages,f'全部 {pages} 页渲染后都是单一纯色（空白页），不予放行')
    if 'pages' in (spec or {}):need(pages==spec['pages'],f"规格不符：页数 {pages}，要求 {spec['pages']}")
    notes=([f'第 {_pages(blank)} 页呈纯色空白，请确认是否有意'] if blank else [])+([f'第 {_pages(odd)} 页尺寸异常'] if odd else [])
    return (f"PDF 共 {pages} 页，已逐页渲染；页面尺寸 {'、'.join(f'{k}×{v}' for k,v in sizes.items())}"
            +(f'；提示：{"；".join(notes)}' if notes else '')+'。程序渲染成功不代表内容合格，须人工逐页核对内容与版面')

def _pages(pages):return '、'.join(str(i) for i in pages)

MADE={'generated':'生成','edited':'编辑','composed':'合成','original':'原件','layout':'排版'}     # how a file was made; refs are asset ids it was made from
def provenance(item,take,assets,host=None):
    """One output file's production record, from what the producer says plus what the host reports. Only what is known is kept:
    a model that cannot be named stays absent, and nothing here proves authorship or rights."""
    item=item or {}
    need(isinstance(item,dict) and set(item)<={'method','tool','model','refs','note'},'制作来源只能含 method、tool、model、refs、note')
    method=item.get('method')
    need(method is None or method in MADE,f'method 须是 {sorted(MADE)} 之一')
    refs=item.get('refs',list(take) if method in ('edited','composed',None) else [])
    need(isinstance(refs,list) and all(r in assets for r in refs),'refs 须是本项目已登记的素材编号')
    out={k:text(item[k]) for k in ('tool','model','note') if text(item.get(k))}
    host=host or {}
    session=' · '.join(x for x in (host.get('tool',''),host.get('model','')) if x)      # what the host reported about itself: the session the file was registered in, never the tool or model that made it
    if session and method in ('generated','edited','composed',None):out['session']=session
    return {**({'method':method} if method else {}),**out,**({'refs':refs} if refs else {})} or None
def provenance_gap(asset):
    """Why a client file cannot go out for publishing yet, or '' when its production record is enough to check where it came from."""
    m=asset.get('made') or {}
    if not m.get('method'):return '没有制作方式'
    if m['method'] in ('generated','edited','composed') and not m.get('tool'):return '没有制作工具'
    if m['method'] in ('edited','composed') and not m.get('refs'):return '没有所依据的原件或前序作品'
    return ''

def verify_history(root,d):
    """Records written by earlier versions (freeze, candidate, review, opinion, sign) stay readable and are checked as they were; this version writes none of them."""
    for i in d.get('history',[]):
        need(sha(json.loads((root/i['path']).read_text(encoding='utf8')))==i['hash'],'内部证据已修改 '+i['path'])
    for key in ('criteria','candidate','assess','opinion','sign','return-work','revoke'):
        if key in d:
            x=d[key].copy();h=x.pop('hash')
            need(sha(x)==h and any(i['hash']==h for i in d['history']),'当前记录有变 '+key)

def rules_for(d,role):
    """The self-check clauses that apply to one expert's work on this project: the shared ones, the expert's own, those of the use, and those of the modules the delivery scope enables.
    Clauses that only apply in some commissions are listed apart so the expert can say they do not apply, instead of silently skipping them."""
    c=d['contract'];enabled=c.get('plan',{}).get('modules',{})
    rows={k:v for k,v in RULES.items() if k.startswith('S') or k[:2]==role or k.startswith('U') and v[1]==c['use'] or k.startswith('M') and v[1] in enabled}
    return rows,{k:v for k,v in OPTIONAL.items() if k in rows}
