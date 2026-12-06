"""Export an offline StarryNet dashboard from the example's recorded frames."""
import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path, help='Folder with position/, delay/ and run_state.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / 'index.html')
    parser.add_argument('--desktop-evidence', action='store_true',
                        help='Attach the Docker Desktop run receipt from the same folder')
    parser.add_argument('--evidence', type=Path,
                        help='Attach a run_evidence.json (default: RUN/run_evidence.json)')
    args = parser.parse_args()
    status = json.loads((args.run / 'run_state.json').read_text(encoding='utf-8'))
    catalog_file = args.run / 'tle_metadata.json'
    catalog = json.loads(catalog_file.read_text(encoding='utf-8')) if catalog_file.exists() else {
        'source': 'StarryNet 合成星座', 'start_utc': '2022-01-01T01:00:00+00:00', 'isl_policy': 'StarryNet grid',
        'satellites': [{'id': n + 1, 'name': f'SAT {n + 1}', 'norad': None} for n in range(status['satellites'])],
    }
    frames, changes = [], []
    previous = {}
    start = datetime.fromisoformat(catalog['start_utc'])
    for i in range(status['frames']):
        lla = np.loadtxt(args.run / 'position' / f'{i}.txt', delimiter=',', ndmin=2)
        matrix = np.loadtxt(args.run / 'delay' / f'{i + 1}.txt', delimiter=',', ndmin=2)
        a, b = np.where(np.triu(matrix, 1) > 0)
        links = [[int(x + 1), int(y + 1), float(matrix[x, y])] for x, y in zip(a, b)]
        ground = {g['id']: tuple(x for x, y, _ in links if y == g['id']) for g in status['ground']}
        if i:
            for gs, ids in ground.items():
                if previous[gs] != ids:
                    changes.append({'frame': i + 1, 'gs': gs, 'before': previous[gs], 'after': ids})
        previous = ground
        frames.append({'utc': (start + timedelta(seconds=i)).strftime('%Y-%m-%d %H:%M:%S'),
                       'lla': lla.round(5).tolist(), 'links': links})
    features = json.loads((ROOT / 'data' / 'ne_110m_land.geojson').read_text(encoding='utf-8'))['features']
    land = []
    for feature in features:
        geo = feature['geometry']
        polygons = geo['coordinates'] if geo['type'] == 'MultiPolygon' else [geo['coordinates']]
        land.extend([[[round(x, 3), round(y, 3)] for x, y in polygon[0]] for polygon in polygons])
    run = {'status': status, 'catalog': catalog, 'frames': frames, 'changes': changes, 'land': land}
    if args.desktop_evidence:
        evidence = json.loads((args.run / 'desktop_run.json').read_text(encoding='utf-8'))
        if evidence['state'] != 'completed':
            parser.error('Only a completed Desktop run can be exported')
        run['desktop'] = evidence
    evidence_path = args.evidence or (args.run / 'run_evidence.json')
    if evidence_path.exists():
        run['evidence'] = json.loads(evidence_path.read_text(encoding='utf-8'))
    payload = json.dumps(run, ensure_ascii=False, separators=(',', ':'))
    template = (ROOT / 'local_lab' / 'dashboard.html').read_text(encoding='utf-8')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(template.replace('/*__RUN_DATA__*/', payload.replace('<', '\\u003c')),
                           encoding='utf-8')
    print(f'DASHBOARD: {len(frames)} frames, {len(changes)} ground link changes')
    print(args.output.resolve())


if __name__ == '__main__':
    main()
