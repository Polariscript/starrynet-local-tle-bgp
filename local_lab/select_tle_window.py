"""Find a fully connected TLE window for the StarryNet grid demonstration.

The link rules are not changed: the same ``pick_grid`` used by the Observer
selects five real orbital planes and five real satellites per plane, then this
helper checks every candidate start against the two configured ground stations.
"""
import argparse
import json
import sys
from datetime import timedelta
from pathlib import Path

import numpy as np
from skyfield.api import load, wgs84
from skyfield.framelib import itrs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from starrynet.tle_driver import parse_tle, pick_grid


def assess(sats, timescale, start, offsets, ground_vectors, ground_normals, minimum_elevation):
    times = timescale.from_datetimes([start + timedelta(seconds=int(x)) for x in offsets])
    xyz = np.array([sat.at(times).frame_xyz(itrs).km.T for sat in sats]).transpose(1, 0, 2)
    delta = xyz[:, None, :, :] - ground_vectors[None, :, None, :]
    distance = np.linalg.norm(delta, axis=-1)
    sine = np.einsum('tgsd,gd->tgs', delta, ground_normals) / distance
    allowed = np.where(sine >= np.sin(np.deg2rad(minimum_elevation)), distance, np.inf)
    return np.where(np.isfinite(allowed.min(axis=2)), allowed.argmin(axis=2) + 1, 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tle', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--inclination', type=float, default=53)
    parser.add_argument('--altitude', type=float, default=550)
    parser.add_argument('--rows', type=int, default=5)
    parser.add_argument('--columns', type=int, default=5)
    parser.add_argument('--duration', type=int, default=100)
    parser.add_argument('--ground', action='append', default=[],
                        help='lat,lon, repeatable; defaults to Frankfurt and Austria')
    parser.add_argument('--minimum-elevation', type=float, default=25)
    parser.add_argument('--step-minutes', type=int, default=6)
    parser.add_argument('--samples', type=int, default=240)
    args = parser.parse_args()
    ground_ll = args.ground or ['50.110924,8.682127', '46.635700,14.311817']
    ground = [wgs84.latlon(*map(float, item.split(','))) for item in ground_ll]
    vectors = np.array([item.itrs_xyz.km for item in ground])
    normals = np.array([[np.cos(item.latitude.radians) * np.cos(item.longitude.radians),
                         np.cos(item.latitude.radians) * np.sin(item.longitude.radians),
                         np.sin(item.latitude.radians)] for item in ground])

    timescale = load.timescale(builtin=True)
    catalog = parse_tle(args.tle.read_bytes(), timescale)
    epoch = max(sat.epoch.utc_datetime() for sat in catalog).replace(microsecond=0)
    # The shell filter mirrors pick_grid; only it is independent of start time.
    shell = []
    for sat in catalog:
        model = sat.model
        if not 0 < model.no_kozai or model.ecco > 0.03:
            continue
        altitude = (398600.4418 / (model.no_kozai / 60) ** 2) ** (1 / 3) - 6378.137
        if abs(np.degrees(model.inclo) - args.inclination) <= 1 and abs(altitude - args.altitude) <= 80:
            shell.append(sat)

    backup = None
    for sample in range(args.samples):
        start = epoch + timedelta(minutes=args.step_minutes * sample)
        selected = pick_grid(shell, args.rows, args.columns, args.inclination, args.altitude, start)
        coarse = assess(selected, timescale, start, [0, 20, 40, 60, 80, args.duration - 1],
                        vectors, normals, args.minimum_elevation)
        if not np.all(coarse > 0):
            continue
        full = assess(selected, timescale, start, range(args.duration),
                      vectors, normals, args.minimum_elevation)
        if not np.all(full > 0):
            continue
        changes = [{'frame': index + 1, 'station': station + 26,
                    'previous': int(full[index - 1, station]), 'next': int(full[index, station])}
                   for index in range(1, args.duration) for station in range(len(ground))
                   if full[index, station] != full[index - 1, station]]
        receipt = {
            'latest_tle_epoch_utc': epoch.isoformat(),
            'start_utc': start.isoformat(),
            'criterion': 'First fully connected window on a six-minute grid from the latest epoch '
                         'with at least one ground-station handover.',
            'samples_checked': sample + 1,
            'ground_first': full[0].tolist(),
            'ground_last': full[-1].tolist(),
            'handover_schedule': changes,
        }
        backup = receipt
        if changes:
            break
    if backup is None:
        parser.exit(1, 'No fully connected window in the search range.\n')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(backup, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(backup, ensure_ascii=False))


if __name__ == '__main__':
    main()
