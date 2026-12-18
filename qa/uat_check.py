"""Check what a real commission left behind in a project folder: files and records only, no model call, nothing is changed.

    python qa/uat_check.py PROJECT_FOLDER           (the 12-hex folder under the bound Projects directory)

It does not judge whether a work is good. It checks what can be checked: the materials were registered, the experts that ran,
the owner's choices were recorded, every client work was verified when registered and is still the registered file, nothing was
approved or signed, the deliveries exist and are intact, and (when there are two PDFs of one proposal) which pages differ.
The same check reads a command-line run and a desktop run: both leave the same project folder."""
import sys, hashlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio as s, quality

def page_hashes(path):
    m = quality.pdf_lib()
    with m.open(path) as doc:
        return [hashlib.sha256(p.get_pixmap(matrix=m.Matrix(.5, .5), alpha=False).samples).hexdigest()[:12] for p in doc]

def main(folder):
    root = Path(folder).resolve()
    d = s.read(root / 'project.json')
    out = []
    def row(ok, text):                         # True PASS, False FAIL, None only to be read (nothing was expected at this stage)
        out.append((ok, text))
    assets, runs = d['assets'], d['runs']
    sources = [a for a in assets.values() if a['audience'] == 'source']
    row(len(sources) >= 1, f'素材登记 {len(sources)} 件：{"、".join(a["name"] for a in sources)}')
    row(bool(runs) and all(r['status'] == 'recorded' for r in runs.values()), '各轮 ' + '，'.join(f"{k}={r['role']}({r['status']})" for k, r in runs.items()))
    mine = [v for v in d['decisions'].values() if v['kind'] == 'confirmed' and v['by'] == 'user']
    row(True if mine else None, f'记下使用者的话 {len(mine)} 条：' + '；'.join(v['value'][:24] for v in mine))
    clients = [a for a in assets.values() if a['audience'] == 'client']
    unchecked = [a['id'] for a in clients if not a.get('check')]
    row(bool(clients) and not unchecked, f'客户作品 {len(clients)} 件，登记时核验过的 {len(clients) - len(unchecked)} 件')
    methods = {}
    for a in clients:methods[(a.get('made') or {}).get('method', '未写')] = methods.get((a.get('made') or {}).get('method', '未写'), 0) + 1
    row(True, f'制作方式 {methods}（generated 生成、edited 编辑、composed 合成、layout 排版、original 原件）')
    changed = {k: v for k, v in ((a['id'], s.file_state(root, a)) for a in assets.values()) if v != 'ok'}
    row(not changed, '登记的文件均与登记一致' if not changed else f'被改动或缺失：{changed}')
    row(not any(k in d for k in ('criteria', 'candidate', 'assess', 'opinion', 'sign', 'history')) and not (root / 'reviews').exists(), '没有冻结、候选、评审、采用、签收记录')
    for k, e in d['exports'].items():
        files = s.export_files(e)
        good = all(s.file_state(root, f) == 'ok' for f in files)
        row(good, f"交付 {k}：{'、'.join(f['name'] for f in e.get('files', []))}" + (f'；缺口 {e["missing"]}' if e.get('missing') else '') + ('' if good else '（文件已变化）'))
    row(True if d['exports'] else None, f"共 {len(d['exports'])} 次交付")
    pdfs = [(k, f) for k, e in d['exports'].items() for f in e.get('files', []) if f['name'].lower().endswith('.pdf')]
    if len(pdfs) >= 2:
        a, b = (page_hashes(root / pdfs[-2][1]['path']), page_hashes(root / pdfs[-1][1]['path']))
        diff = [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y]
        same = len(a) == len(b)             # two versions of one proposal have the same pages; a different count is a different document
        row(True if same else None, f'最近两份 PDF 页数 {len(a)} 与 {len(b)}' + (f'；内容不同的页：{diff or "无"}' if same else '，不是同一份文件的两版，不比较'))
    ok = all(x is not False for x, _ in out)
    for good, text in out:print(('PASS ' if good else 'INFO ' if good is None else 'FAIL ') + text)
    return 0 if ok else 1

if __name__ == '__main__':
    if len(sys.argv) != 2:raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
