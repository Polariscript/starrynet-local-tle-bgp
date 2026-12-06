"""Reproduce the original Observer from an unmodified source directory."""
import sys
from pathlib import Path

source, run = map(lambda x: Path(x).resolve(), sys.argv[1:])
sys.path.insert(0, str(source))
from starrynet.sn_observer import Observer

for name in ('delay', 'position'):
    (run / name).mkdir(parents=True, exist_ok=True)
obs = Observer(run.name, str(run.parent), 53, 550, 5, 5, 100, 1,
               [[50.110924, 8.682127], [46.635700, 14.311817]], 25, 'OSPF', 1, [[1, 27]])
obs.calculate_delay()
print('BASELINE: position=%d; delay=%d; topology=%s' % (
    len(list((run / 'position').glob('*.txt'))), len(list((run / 'delay').glob('*.txt'))),
    (run / 'Topo_leo_change.txt').is_file()))
