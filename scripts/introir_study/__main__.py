"""Run the frozen scripts with sibling imports ahead of the repository's own run.py."""
import runpy
import sys
from pathlib import Path

here=Path(__file__).resolve().parent
if len(sys.argv)<2 or sys.argv[1] not in ('native','summarize','replay','run','render'):
    raise SystemExit('Usage: python -m scripts.introir_study {native,summarize,replay,run,render} [arguments]')
entry=sys.argv.pop(1)
sys.path.insert(0,str(here))
import design  # Initialize the repository path before establishing sibling-module precedence.
sys.path.remove(str(here))
sys.path.insert(0,str(here))
import run as study_driver  # Older Stage 5 scripts prepend ROOT again when they load.
assert Path(study_driver.__file__).resolve()==here/'run.py'
runpy.run_path(str(here/(entry+'.py')),run_name='__main__')
