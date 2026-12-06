"""Verify a TLE-driven StarryNet topology independently of the exporter.

Checks the source receipt and SHA-256, the 100-frame position/delay layout,
the 5x5 grid edge count, and recomputes sampled satellite positions and
ground-station visibility with Skyfield.
"""
import argparse
import json
import sys
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

import numpy as np
from skyfield.api import load, wgs84

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from starrynet.tle_driver import CELESTRAK, GRID_SPEED_KM_S, parse_tle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tle', type=Path)
    parser.add_argument('run', type=Path)
    parser.add_argument('window', type=Path)
    parser.add_argument('--satellites', type=int, default=25)
    parser.add_argument('--frames', type=int, default=100)
    parser.add_argument('--isl', type=int, default=50)
    parser.add_argument('--gsl', type=int, default=2)
    args = parser.parse_args()

    metadata = json.loads((args.run / 'tle_metadata.json').read_text(encoding='utf-8'))
    window = json.loads(args.window.read_text(encoding='utf-8'))
    raw = args.tle.read_bytes()
    digest = sha256(raw).hexdigest()
    source = args.tle.with_suffix('.source.txt').read_text(encoding='utf-8').splitlines()
    assert source[0] == CELESTRAK and metadata['source'].splitlines() == source
    assert metadata['sha256'] == digest
    timescale = load.timescale(builtin=True)
    catalog = {sat.model.satnum: sat for sat in parse_tle(raw, timescale)}
    ids = [sat['norad'] for sat in metadata['satellites']]
    assert len(catalog) == metadata['catalog_count'] and len(ids) == len(set(ids)) == args.satellites
    assert set(ids) <= catalog.keys()
    positions, delays = args.run / 'position', args.run / 'delay'
    assert {path.name for path in positions.glob('*.txt')} == {f'{i}.txt' for i in range(args.frames)}
    assert {path.name for path in delays.glob('*.txt')} == {f'{i}.txt' for i in range(1, args.frames + 1)}
    ground = [wgs84.latlon(*item) for item in
              (window.get('ground_ll') or [[50.110924, 8.682127], [46.635700, 14.311817]])]
    start = datetime.fromisoformat(metadata['start_utc'])
    assert start == datetime.fromisoformat(window['start_utc'])
    changes, previous = [], None
    for frame in range(1, args.frames + 1):
        matrix = np.loadtxt(delays / f'{frame}.txt', delimiter=',')
        position = np.loadtxt(positions / f'{frame - 1}.txt', delimiter=',')
        assert position.shape == (args.satellites, 3) and np.isfinite(position).all()
        assert matrix.shape == (args.satellites + len(ground),) * 2
        assert np.isfinite(matrix).all() and (matrix >= 0).all()
        assert np.array_equal(matrix, matrix.T) and not np.diag(matrix).any()
        assert np.count_nonzero(np.triu(matrix[:args.satellites, :args.satellites], 1)) == args.isl
        assert np.count_nonzero(matrix[args.satellites:, :args.satellites] > 0, axis=1).tolist() == \
            [1] * len(ground)
        connected = (np.argmax(matrix[args.satellites:, :args.satellites], axis=1) + 1).tolist()
        if previous:
            changes += [{'frame': frame, 'station': index + 26, 'previous': before, 'next': after}
                        for index, (before, after) in enumerate(zip(previous, connected))
                        if before != after]
        previous = connected
        if frame not in (1, 2, args.frames // 2, args.frames - 1, args.frames):
            continue
        time = timescale.from_datetime(start + timedelta(seconds=frame - 1))
        for row, norad in zip(position, ids):
            point = wgs84.geographic_position_of(catalog[norad].at(time))
            np.testing.assert_allclose(
                row, [point.latitude.degrees, point.longitude.degrees, point.elevation.km],
                atol=5.1e-7, rtol=0)
        for index, station in enumerate(ground):
            available = []
            for rank, norad in enumerate(ids, 1):
                elevation, _, distance = (catalog[norad] - station).at(time).altaz()
                if elevation.degrees >= metadata['minimum_elevation_deg']:
                    available.append((distance.km, rank))
            distance, rank = min(available)
            assert connected[index] == rank
            np.testing.assert_allclose(matrix[index + args.satellites, rank - 1],
                                       distance * 1000 / GRID_SPEED_KM_S, atol=0.0051, rtol=0)
    assert changes == window['handover_schedule']
    print(f"CELESTRAK PASS: records={len(catalog)} selected={len(ids)} frames={args.frames} "
          f"ISL/frame={args.isl} GSL/frame={args.gsl} start={start.isoformat()} SHA256={digest}")
    print('HANDOVERS:', json.dumps(changes))


if __name__ == '__main__':
    main()
