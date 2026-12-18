"""Generate the three PDF editions from the Markdown chapters."""
from html import escape
from pathlib import Path
import os, shutil

def article(lines):
    out=[]
    inside=False
    header=False
    for row in [*lines,'']:
        if row.startswith('|---'):continue
        if row.startswith('|'):
            cells=[x.strip() for x in row.strip('|').split('|')]
            if not inside:
                inside=True
                header=True
                out.append('<table class="'+('mod' if len(cells)>5 else '')+'">')
            tag='th' if header else 'td'
            out.append('<tr>'+''.join(f'<{tag}>{escape(x)}</{tag}>' for x in cells)+'</tr>')
            header=False
        else:
            if inside:out.append('</table>');inside=False
            if not row:continue
            tag='aside' if row.startswith('>') else 'h2' if row.startswith('###') else 'p'
            out.append(f'<{tag}>'+escape(row.lstrip('#> '))+f'</{tag}>')
    return ''.join(out)

def render(books,out,version):
    import fitz
    from playwright.sync_api import sync_playwright
    css=Path(__file__).with_name('print.css').read_text(encoding='utf8')
    with sync_playwright() as w:
        browser=w.chromium.launch(executable_path=os.environ.get('CHROMIUM') or shutil.which('chromium'))
        for name,pages in books.items():
            html=f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Harness {name}</title><style>{css}</style>'
            toc=[]
            for n,src in enumerate(pages,1):
                title,*lines=src.splitlines()
                toc.append([1,title,n])
                dense='dense' if sum(r.startswith('|') for r in lines)>=12 else ''
                html+=f'<section class="{dense}"><header><span>HARNESS　 /　 VISUAL STUDIO</span><span>R2　 /　 {version}</span></header>'
                html+=f'<article><h1>{escape(title)}</h1>{article(lines)}</article><footer><span>{name}</span><span>{n:02}　 /　 {len(pages):02}</span></footer></section>'
            page=browser.new_page(viewport=dict(width=794,height=1123))
            page.emulate_media(media='print')
            page.set_content(html)
            page.evaluate('document.body.offsetHeight')
            page.evaluate('document.fonts.ready')
            sizes=page.evaluate("""()=>[...document.querySelectorAll('section')].map(s=>{
                const a=s.querySelector('article'),f=s.querySelector('footer')
                let z=1
                while(f.getBoundingClientRect().top-a.getBoundingClientRect().bottom<48&&z>.65){z-=.01;a.style.zoom=z}
                return Math.round(z*100)})""")
            if min(sizes)<80:raise ValueError('版面过密，请重新编排 '+str(sizes))
            doc=fitz.open(stream=page.pdf(print_background=True,prefer_css_page_size=True),filetype='pdf')
            if len(doc)!=len(toc) or any(not p.get_text().startswith('HARNESS') for p in doc):
                raise ValueError('分页错误 '+name)
            doc.set_toc(toc)
            doc.save(out/(name+'.pdf'),garbage=4,deflate=True)
            print(name,len(doc),'pages')
            doc.close()
            page.close()
        browser.close()
