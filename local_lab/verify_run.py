"""Check the demonstration artifacts with data independent of the exporter."""
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from skyfield.api import load, wgs84

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from starrynet.tle_driver import parse_tle, GRID_SPEED_KM_S


def verify(run, reference=None):
    def read(kind, index):
        return np.loadtxt(run / kind / f'{index}.txt', delimiter=',')
    raw = (ROOT / 'tle' / 'Starlink.tle').read_bytes()
    md = json.loads((run / 'tle_metadata.json').read_text(encoding='utf-8'))
    state = json.loads((run / 'run_state.json').read_text(encoding='utf-8'))
    assert md['sha256'] == hashlib.sha256(raw).hexdigest()
    ts = load.timescale(builtin=True)
    catalog = {sat.model.satnum: sat for sat in parse_tle(raw, ts)}
    assert len(catalog) == md['catalog_count'] == 3023
    try:
        parse_tle(raw.replace(b'1 44238', b'1 44239', 1), ts)
    except ValueError:
        pass
    else:
        raise AssertionError('Malformed TLE was accepted')
    sats = [catalog[s['norad']] for s in md['satellites']]
    assert len({sat.model.satnum for sat in sats}) == len(sats) == 25
    assert state['frames'] == 100 and state['mode'] == 'topology-only'
    start = datetime.fromisoformat(md['start_utc'])
    assert len(list((run / 'position').glob('*.txt'))) == 100
    assert len(list((run / 'delay').glob('*.txt'))) == 100
    ground = [wgs84.latlon(g['lat'], g['lon']) for g in state['ground']]
    changes = []
    previous = None
    for frame in range(1, 101):
        lla, delay = read('position', frame - 1), read('delay', frame)
        assert lla.shape == (25, 3) and np.isfinite(lla).all()
        assert delay.shape == (27, 27) and np.all(delay >= 0)
        assert np.array_equal(delay, delay.T) and not np.diag(delay).any()
        assert np.count_nonzero(np.triu(delay[:25, :25], 1)) == 50
        current = np.argwhere(delay[25:, :25] > 0)
        assert len(current) == 2
        if previous is not None and not np.array_equal(previous, current):
            changes.append(frame)
        previous = current
        if frame not in (1, 2, 20, 41, 66, 90, 100):
            continue
        t = ts.from_datetime(start + timedelta(seconds=frame - 1))
        geo = sats[0].at(t)
        pt = wgs84.geographic_position_of(geo)
        np.testing.assert_allclose(lla[0], [pt.latitude.degrees, pt.longitude.degrees, pt.elevation.km],
                                   atol=5.1e-7, rtol=0)
        for g, topo in enumerate(ground):
            candidates = []
            for i, sat in enumerate(sats):
                altitude, _, distance = (sat - topo).at(t).altaz()
                if altitude.degrees >= md['minimum_elevation_deg']:
                    candidates.append((distance.km, i))
            nearest, index = min(candidates)
            assert np.flatnonzero(delay[25 + g]).tolist() == [index]
            np.testing.assert_allclose(delay[25 + g, index], nearest * 1000 / GRID_SPEED_KM_S,
                                       atol=0.0051, rtol=0)
    assert changes == [20, 41, 66, 90]
    topology = (run / 'Topo_leo_change.txt').read_text()
    assert list(map(int, re.findall(r'^time (\d+):$', topology, re.M))) == changes + [100]
    print('TLE PASS: catalog=3023; satellites=25; frames=100; 50 ISLs/frame; 2 GSLs/frame; changes=20,41,66,90')
    if reference:
        new, original = reference
        files = ['Topo_leo_change.txt'] + [f'position/{i}.txt' for i in range(100)] + [
            f'delay/{i}.txt' for i in range(1, 101)]
        for name in files:
            assert (new / name).read_bytes() == (original / name).read_bytes(), name
        print('SYNTHETIC PASS: 201 reference topology files byte-identical')


if __name__ == '__main__':
    if len(sys.argv) not in (2, 4):
        raise SystemExit('Usage: verify_run.py TLE_RUN [SYNTHETIC_RUN ORIGINAL_RUN]')
    verify(Path(sys.argv[1]), tuple(map(Path, sys.argv[2:])) or None)
