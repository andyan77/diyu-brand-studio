"""Fixed synthetic fixtures for tests and replays. Never substitute these for a person's own judgement of a work."""
from pathlib import Path
import paths
import studio as s

def sandbox(folder):
    """A throw-away directory the development gate may open: it carries the same marker as the default sandbox."""
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    paths.mark_root(folder,'sandbox')
    return folder

def go(p,*args):
    """One workspace command, as the model would run it, against project folder p (the revision is looked up, so a test does not track it)."""
    q=s.parser().parse_args([str(p),*map(str,args)])
    if q.cmd not in ('show','verify','health','audit','init','works'):q.expect=s.read(Path(p)/'project.json')['revision']
    return s.run(q)
