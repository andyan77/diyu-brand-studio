from qa import fixtures as fx
import unittest
import delivery as de
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import studio

class Delivery(unittest.TestCase):
    def setUp(self):
        self.d={'contract':{},'assets':{a:dict(mime='image/png',sha256='same',audience='client') for a in 'ab'}}
    def plan(self,**q):
        de.install(self.d,de.make(self.d,'custom',q,basis='测试'))
    def audit(self,*items):
        return de.audit(self.d,['a','b'],[dict(module=k,asset=a,label=t) for k,a,t in items])
    def test_defaults(self):
        for k,n in dict(pitch=0,essential=12,standard=24,campaign=36,ecommerce=24,custom=0).items():
            self.assertEqual(de.make({},k,basis='test')['total'],n)
    def test_overrides(self):
        self.plan(hero=48)
        self.assertEqual(self.audit(('hero','a','1'))['missing'],{'hero':47})
        self.plan()
        self.assertFalse(self.audit()['missing'])
        self.assertEqual(self.d['plans'][0]['total'],48)
        for n in (-1,True,1.5):
            with self.assertRaises(ValueError):self.plan(hero=n)
    def test_duplicate(self):
        self.plan(hero=1,detail=1)
        with self.assertRaises(ValueError):self.audit(('hero','a','1'),('detail','b','2'))
    def test_multipage(self):
        self.plan(concept=2,proposal=1)
        self.assertFalse(self.audit(('concept','a','p1'),('concept','a','p2'),('proposal','a','全案'))['missing'])
        self.d['assets']['a']['audience']='internal'
        with self.assertRaises(ValueError):self.audit(('concept','a','p1'))
    def test_handoff_and_revision(self):
        with TemporaryDirectory() as t:
            p=fx.sandbox(t)/'case'
            def go(*a):return studio.run(studio.parser().parse_args([str(p),*a]))
            go('init','--title','A','--brief',str(studio.BASE/'sample/brief.md'),'--use','pitch','--deliver','提案','--accept','可读')
            go('plan','essential','--basis','test')
            r=Path(go('start','V2','--job','光影'))
            go('plan','standard','--basis','change')
            with ZipFile(r.parent/'input.zip') as z:
                self.assertIn('12 张',z.read('交付范围.md').decode())
                self.assertIn('V2.md',z.namelist())
            self.assertEqual(studio.read(p/'project.json')['contract']['plan']['total'],24)
