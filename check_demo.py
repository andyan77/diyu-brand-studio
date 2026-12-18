"""Check the archived client sample without claiming a browser preview."""
import base64
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import demo,paths,studio

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images=[]
    def handle_starttag(self,tag,attrs):
        if tag=='img':
            meta=dict(attrs)
            assert meta['alt']
            kind,data=meta['src'].split(',',1)
            assert kind=='data:image/png;base64'
            self.images.append(base64.b64decode(data,validate=True))

with TemporaryDirectory() as folder:
    paths.mark_root(folder,'sandbox')
    p=Path(folder)/'demo'
    demo.main(p)
    with ZipFile(p/'exports/e0001.zip') as z:
        html=z.read('J03.html').decode('utf8')
        assert '演练内部记录' not in html
        page=Page()
        page.feed(html)
        assert page.images==[(studio.BASE/'sample'/name).read_bytes() for name in ('shadow.png','figure.png')]
        print('HTML 图片顺序、替代文字、两份 PNG 字节和客户包边界检查通过')
