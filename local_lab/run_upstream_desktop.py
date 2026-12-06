"""Run the unmodified upstream Observer topology through the Desktop adapter."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from starrynet.sn_observer import Observer
from starrynet.sn_utils import sn_load_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('runs/upstream-desktop'))
    parser.add_argument('--smoke', action='store_true')
    options = parser.parse_args()

    os.chdir(ROOT)
    stations = [[50.110924, 8.682127], [46.635700, 14.311817]]
    saved_argv = sys.argv
    try:
        sys.argv = [saved_argv[0]]
        cfg = sn_load_file('./config.json', stations)
    finally:
        sys.argv = saved_argv

    file_path = './' + str(cfg.cons_name) + '-' + str(cfg.orbit_number) + '-' + str(
        cfg.sat_number) + '-' + str(cfg.satellite_altitude) + '-' + str(
            cfg.inclination) + '-' + str(cfg.link_style) + '-' + str(cfg.link_policy)
    output = options.output.resolve()
    topology = output / file_path
    # The upstream Observer owns the calculation; precreating directories avoids
    # its Linux-only mkdir branch when the unchanged source runs on Windows.
    for name in ('delay', 'position'):
        (topology / name).mkdir(parents=True, exist_ok=True)

    observer = Observer(file_path, str(output), cfg.inclination,
                        cfg.satellite_altitude, cfg.orbit_number, cfg.sat_number,
                        cfg.duration, cfg.antenna_number, stations,
                        cfg.antenna_inclination, cfg.intra_routing, 1, [[1, 27]])
    observer.calculate_delay()

    planned = [(2, 'utility'), (3, 'ping'), (4, 'iPerf3'), (5, 'damage'),
               (10, 'recovery'), (15, 'route table'), (20, 'next-hop')]
    planned.extend((frame, 'ping') for frame in range(35, 80))
    state = {
        'mode': 'upstream-observer+docker-desktop-adapter',
        'state': 'topology-complete',
        'frames': cfg.duration,
        'satellites': cfg.orbit_number * cfg.sat_number,
        'ground': [
            {'id': 26, 'name': 'Frankfurt', 'lat': stations[0][0], 'lon': stations[0][1]},
            {'id': 27, 'name': 'Austria', 'lat': stations[1][0], 'lon': stations[1][1]},
        ],
        'planned_events': [{'frame': frame, 'name': name} for frame, name in sorted(planned)],
    }
    (topology / 'run_state.json').write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'UPSTREAM_OBSERVER: frames={cfg.duration}, satellites={state["satellites"]}, '
          f'topology={topology}', flush=True)

    cmd = [sys.executable, str(ROOT / 'local_lab' / 'desktop_runtime.py'), str(topology)]
    if options.smoke:
        cmd.append('--smoke')
    return subprocess.run(cmd, cwd=ROOT, check=False).returncode


if __name__ == '__main__':
    raise SystemExit(main())
