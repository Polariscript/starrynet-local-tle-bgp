"""Propagate catalog elements and emit the Observer's existing file protocol."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from skyfield.api import EarthSatellite, load, wgs84
from skyfield.framelib import itrs

CELESTRAK = 'https://celestrak.org/NORAD/elements/gp.php?GROUP=starlink&FORMAT=tle'
GRID_SPEED_KM_S = 17.31 / 29.5 * 299792.458  # Existing StarryNet link-delay model.


def parse_tle(raw, ts):
    lines = [line.rstrip() for line in raw.decode('ascii').splitlines() if line.strip()]
    result = {}
    def validate(line, number):
        if len(line) != 69 or not line.startswith(number + ' ') or not line[-1].isdigit():
            raise ValueError(f'Malformed TLE line: {line!r}')
        checksum = sum(int(x) if x.isdigit() else (x == '-') for x in line[:68])
        if checksum % 10 != int(line[-1]):
            raise ValueError(f'TLE checksum does not match for {line[2:7]}')
    i = 0
    while i < len(lines):
        name = None
        if not lines[i].startswith('1 '):
            name = lines[i].removeprefix('0 ').strip()
            i += 1
        if i + 1 >= len(lines):
            raise ValueError('Incomplete TLE record')
        line1, line2 = lines[i:i + 2]
        i += 2
        validate(line1, '1')
        validate(line2, '2')
        if line1[2:7] != line2[2:7]:
            raise ValueError('TLE line 1 and line 2 have different catalog numbers')
        sat = EarthSatellite(line1, line2, name or line1[2:7], ts)
        key = sat.model.satnum
        if key not in result or sat.epoch.tt > result[key].epoch.tt:
            result[key] = sat
    if not result:
        raise ValueError('No valid satellite records in TLE input')
    return list(result.values())


def circular_gap(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


def pick_grid(catalog, rows, columns, inclination, altitude, start):
    """Choose real orbital planes and phase-match rows; never invent elements."""
    groups = []
    shell = []
    for sat in catalog:
        m = sat.model
        inc, raan = np.degrees((m.inclo, m.nodeo))
        if not 0 < m.no_kozai or m.ecco > 0.03:
            continue
        h = (398600.4418 / (m.no_kozai / 60) ** 2) ** (1 / 3) - 6378.137
        age = abs((start - sat.epoch.utc_datetime()).total_seconds()) / 86400
        if abs(inc - inclination) > 1 or abs(h - altitude) > 80 or age > 7:
            continue
        phase = np.degrees(m.mo + m.argpo) + np.degrees(m.no_kozai) * (
            (start - sat.epoch.utc_datetime()).total_seconds() / 60)
        shell.append((float(raan), float(phase % 360), sat, age))
    # Cut the circular ordering at its largest gap (including the 360° seam).
    shell.sort(key=lambda item: (item[0], item[2].model.satnum))
    if shell:
        raans = [item[0] for item in shell]
        gaps = np.diff(raans + [raans[0] + 360])
        cut = int(np.argmax(gaps)) + 1
        shell = shell[cut:] + shell[:cut]
    for item in shell:
        if not groups or circular_gap(item[0], groups[-1][0][0]) > 2:
            groups.append([])
        groups[-1].append(item)
    groups = [group for group in groups if len(group) >= columns]
    if len(groups) < rows:
        raise ValueError(f'Only {len(groups)} candidate RAAN groups have >= {columns} satellites '
                         f'near {inclination} deg, {altitude} km and within 7 days of UTC start; '
                         f'{rows} needed. Choose fresh TLE/time or a smaller grid.')
    # Minimize the angular span of consecutive candidate planes.
    candidates = [groups[i:] + groups[:i] for i in range(len(groups))]
    planes = min((option[:rows] for option in candidates),
                 key=lambda g: (g[-1][0][0] - g[0][0][0]) % 360)
    ordered = sorted(planes[0], key=lambda x: (x[1], x[2].model.satnum))
    # Choose the most compact group of consecutive phases, including wraparound.
    seq = ordered + ordered
    first = min((seq[i:i + columns] for i in range(len(ordered))),
                key=lambda g: (g[-1][1] - g[0][1]) % 360)
    selected = list(first)
    for group in planes[1:]:
        available = sorted(group, key=lambda x: x[2].model.satnum)
        for _, phase, _, _ in first:
            picked = min(range(len(available)), key=lambda i: circular_gap(available[i][1], phase))
            selected.append(available.pop(picked))
    return [item[2] for item in selected]


def write_tle_topology(observer, output):
    raw = Path(observer.tle_file).read_bytes()
    ts = load.timescale(builtin=True)
    catalog = parse_tle(raw, ts)
    if observer.start_utc:
        start = datetime.fromisoformat(observer.start_utc.replace('Z', '+00:00'))
        if start.utcoffset() is None:
            raise ValueError('Specify a timezone for --start-utc, for example 2022-09-14T12:00:00Z')
        start = start.astimezone(timezone.utc)
    else:
        start = max(sat.epoch.utc_datetime() for sat in catalog).replace(microsecond=0)
    rows, cols = observer.orbit_number, observer.sat_number
    duration = observer.duration
    if duration < 2 or rows < 1 or cols < 1 or observer.antenna_number < 1:
        raise ValueError('Positive grid and antenna count and at least 2 frames required')
    model = pick_grid(catalog, rows, cols, observer.inclination, observer.satellite_altitude, start)
    count = len(model)
    ground = [wgs84.latlon(lat, lon) for lat, lon in observer.GS_lat_long]
    times = ts.from_datetimes([start + timedelta(seconds=i) for i in range(duration)])
    position = np.empty((duration, count, 3))
    xyz = np.empty_like(position)
    for index, sat in enumerate(model):
        geo = sat.at(times)
        if any(message is not None for message in geo.message):
            raise ValueError(f'SGP4 propagation failed for NORAD {sat.model.satnum}: {geo.message}')
        lat, lon = wgs84.latlon_of(geo)
        position[:, index] = np.column_stack((lat.degrees, lon.degrees, wgs84.height_of(geo).km))
        xyz[:, index] = geo.frame_xyz(itrs).km.T
    if not np.isfinite(position).all() or not np.isfinite(xyz).all():
        raise ValueError('SGP4 produced non-finite coordinates')
    edges = set()
    for r in range(rows):
        for c in range(cols):
            a = r * cols + c
            for b in (r * cols + ((c + 1) % cols), ((r + 1) % rows) * cols + c):
                if a != b:
                    edges.add(tuple(sorted((a, b))))
    gs_data = []
    for g in ground:
        lat, lon = g.latitude.radians, g.longitude.radians
        up = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
        gs_data.append((g.itrs_xyz.km, up))
    for t in range(duration):
        matrix = np.zeros((count + len(ground), count + len(ground)))
        for a, b in edges:
            delay = np.linalg.norm(xyz[t, a] - xyz[t, b]) * 1000 / GRID_SPEED_KM_S
            matrix[a, b] = matrix[b, a] = delay
        for g, (ecef, up) in enumerate(gs_data):
            relative = xyz[t] - ecef
            slant = np.linalg.norm(relative, axis=1)
            el = np.degrees(np.arcsin(np.clip((relative @ up) / slant, -1, 1)))
            visible = np.flatnonzero(el >= observer.antenna_inclination)
            nearest = visible[np.argsort(slant[visible], kind='stable')][:observer.antenna_number]
            delay = slant[nearest] * 1000 / GRID_SPEED_KM_S
            matrix[count + g, nearest] = matrix[nearest, count + g] = delay
        np.savetxt(output / 'position' / f'{t}.txt', position[t], fmt='%.6f', delimiter=',')
        np.savetxt(output / 'delay' / f'{t + 1}.txt', matrix, fmt='%.2f', delimiter=',')
    receipt = Path(observer.tle_file).with_suffix('.source.txt')
    metadata = {
        'source': receipt.read_text(encoding='utf-8').strip() if receipt.exists() else Path(observer.tle_file).name,
        'sha256': hashlib.sha256(raw).hexdigest(),
        'catalog_count': len(catalog), 'start_utc': start.isoformat(),
        'propagator': 'Skyfield / SGP4', 'minimum_elevation_deg': observer.antenna_inclination,
        'isl_policy': 'StarryNet static grid (logical; does not test Earth occlusion)',
        'satellites': [{'id': i + 1, 'name': sat.name, 'norad': sat.model.satnum,
                        'epoch_utc': sat.epoch.utc_iso(places=2)}
                       for i, sat in enumerate(model)],
    }
    (output / 'tle_metadata.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
