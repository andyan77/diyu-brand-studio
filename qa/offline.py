"""Test the generated offline form, including both original R2 sample judgements."""
import sys, tempfile, os, shutil, json
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from tools import build
with tempfile.TemporaryDirectory() as t,sync_playwright() as pw:
    path=Path(t)/'card.html'
    path.write_bytes(build.outputs()['离线验收表.html'])
    b=pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'))
    p=b.new_page()
    p.context.set_offline(True)
    for f in sorted((root/'evals/fixtures').glob('*.json')):
        p.goto(path.as_uri())
        p.set_input_files('#file',str(f))
        p.wait_for_selector('#rowS01')
        assert p.get_attribute('#status','data-r')==json.loads(f.read_text(encoding='utf8'))['overall']
        if p.get_attribute('#status','data-r')=='P':
            p.fill('#rowS01 .fact','漂亮')
            assert p.get_attribute('#status','data-r')=='U'
        with p.expect_download() as saved:p.click('#save')
        assert json.loads(saved.value.path().read_text(encoding='utf8'))['overall']==p.get_attribute('#status','data-r')
    print('PASS offline form / both fixtures / missing evidence / JSON export')
    b.close()
