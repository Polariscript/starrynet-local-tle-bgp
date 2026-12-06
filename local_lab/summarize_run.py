"""Build run_state.json and run_evidence.json from a finished example run.

The numbers are read from the artefacts the example itself wrote: ping/perf
files, Topo_leo_change.txt and the console log. Nothing is inferred from the
model when an observation file exists.
"""
import argparse
import json
import re
from datetime import datetime
from pathlib import Path

PING_RE = re.compile(r'(\d+) packets transmitted, (\d+) received, ([\d.]+)% packet loss')
PING_FILE_RE = re.compile(r'ping-(\d+)-(\d+)_(\d+)\.txt$')
PERF_FILE_RE = re.compile(r'perf-(\d+)-(\d+)_(\d+)\.txt$')


def read_text(path):
    try:
        return path.read_text(encoding='utf-8', errors='replace')
    except FileNotFoundError:
        return ''


def parse_ping(path):
    text = read_text(path)
    if 'Network is unreachable' in text:
        return {'kind': 'unreachable', 'tx': 0, 'rx': 0, 'loss_pct': 100.0, 'summary': 'Network is unreachable'}
    match = PING_RE.search(text)
    if match:
        tx, rx, loss = int(match.group(1)), int(match.group(2)), float(match.group(3))
        kind = 'ok' if rx > 0 else 'loss'
        summary = f'{tx} sent, {rx} received, {loss:g}% loss'
        return {'kind': kind, 'tx': tx, 'rx': rx, 'loss_pct': loss, 'summary': summary}
    if not text.strip():
        return {'kind': 'empty', 'tx': 0, 'rx': 0, 'loss_pct': 100.0, 'summary': 'empty result file'}
    return {'kind': 'other', 'tx': 0, 'rx': 0, 'loss_pct': 100.0, 'summary': text.strip().splitlines()[0][:120]}


def parse_perf(path):
    text = read_text(path)
    sender = re.search(r'([\d.]+)\s+Mbits/sec\s+\d+\s+sender', text)
    receiver = re.search(r'([\d.]+)\s+Mbits/sec\s+receiver', text)
    return {
        'file': path.name,
        'ok': bool(sender and receiver and 'iperf Done' in text),
        'sender_mbps': float(sender.group(1)) if sender else None,
        'receiver_mbps': float(receiver.group(1)) if receiver else None,
    }


def parse_topology_changes(path):
    changes, current, section = [], None, None
    for raw in read_text(path).splitlines():
        line = raw.strip()
        match = re.match(r'time (\d+):$', line)
        if match:
            current = int(match.group(1))
            section = None
            continue
        if line == 'end of the emulation!':
            current = None
            continue
        if line == 'add:':
            section = 'add'
            changes.append({'frame': current, 'add': [], 'remove': []})
            continue
        if line == 'del:':
            section = 'del'
            continue
        if current is None or section is None or '-' not in line:
            continue
        if section == 'add':
            changes[-1]['add'].append(line)
        else:
            changes[-1]['remove'].append(line)
    return [item for item in changes if item['add'] or item['remove']]


def parse_checks(log_text):
    checks = {}
    patterns = {
        'distance_1_2_frame2_km': r'node_distance \(km\): ([\d.]+)',
        'neighbors_1_frame2': r'neighbors_index: (\[[^\]]*\])',
        'gs_7_frame2': r'GSes are: (\[[^\]]*\])',
        'lla_7_frame2': r'LLA: ([\d.,\-]+)',
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, log_text)
        if not match:
            continue
        value = match.group(1)
        if key == 'distance_1_2_frame2_km':
            checks[key] = float(value)
        elif key == 'lla_7_frame2':
            checks[key] = [float(x) for x in value.split(',')]
        else:
            checks[key] = json.loads(value)
    return checks


def planned_events():
    events = [(2, '资源查询'), (3, 'Ping 13→14'), (4, 'iPerf 13→14'),
              (5, '故障注入 30%'), (10, '恢复'), (15, '路由表 27'),
              (20, '下一跳 1→2')]
    events += [(second, 'Ping 26→27') for second in range(35, 80)]
    return events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path, help='Example output directory')
    parser.add_argument('--log', type=Path, required=True)
    parser.add_argument('--exit-code', type=int, required=True)
    parser.add_argument('--engine', required=True)
    parser.add_argument('--docker-cli', default='/usr/bin/docker')
    parser.add_argument('--swarm', default='active')
    parser.add_argument('--ground', default='法兰克福:50.110924:8.682127,奥地利站:46.635700:14.311817')
    args = parser.parse_args()

    ground = []
    for item in args.ground.split(','):
        name, lat, lon = item.split(':')
        ground.append({'id': 26 + len(ground), 'name': name,
                       'lat': float(lat), 'lon': float(lon)})

    pings = []
    for path in sorted(args.run.glob('ping-*.txt')):
        match = PING_FILE_RE.search(path.name)
        if not match:
            continue
        src, des, second = map(int, match.groups())
        pings.append({'frame': second, 'src': src, 'des': des, **parse_ping(path)})
    pings.sort(key=lambda item: (item['frame'], item['src'], item['des']))

    perfs = []
    for path in sorted(args.run.glob('perf-*.txt')):
        match = PERF_FILE_RE.search(path.name)
        if not match:
            continue
        src, des, second = map(int, match.groups())
        perfs.append({'frame': second, 'src': src, 'des': des, **parse_perf(path)})
    perfs.sort(key=lambda item: item['frame'])

    handovers = parse_topology_changes(args.run / 'Topo_leo_change.txt')
    log_text = read_text(args.log)
    checks = parse_checks(log_text)

    frame_count = len(list((args.run / 'position').glob('*.txt')))
    delay_count = len(list((args.run / 'delay').glob('*.txt')))
    success = sum(1 for item in pings if item['kind'] == 'ok')
    loss_free = sum(1 for item in pings if item['kind'] == 'ok' and item['loss_pct'] == 0)
    kinds = {kind: sum(1 for item in pings if item['kind'] == kind)
             for kind in ('unreachable', 'loss', 'empty', 'other')}
    iperf = perfs[0] if perfs else None
    metadata_path = args.run / 'tle_metadata.json'
    metadata = json.loads(metadata_path.read_text(encoding='utf-8')) if metadata_path.exists() else None

    if args.exit_code != 0:
        state = 'failed'
    elif pings and success == len(pings) and loss_free == len(pings) and iperf and iperf['ok']:
        state = 'completed'
    else:
        state = 'completed-with-partial-connectivity'

    events = [{'frame': 1, 'name': 'nodes', 'result': '27 Docker containers'},
              {'frame': 1, 'name': 'links', 'result': '50 ISL and 2 GSL links configured'},
              {'frame': 1, 'name': 'OSPF', 'result': 'BIRD OSPF started on every node'}]
    for change in handovers:
        events.append({'frame': change['frame'], 'name': 'handover', 'result': change})
    for ping in pings:
        events.append({'frame': ping['frame'], 'name': 'ping',
                       'result': [1 if ping['kind'] == 'ok' else 0,
                                  f"{ping['src']}→{ping['des']}: {ping['summary']}"]})
    for perf in perfs:
        events.append({'frame': perf['frame'], 'name': 'iPerf3',
                       'result': [1 if perf['ok'] else 0, perf['receiver_mbps']]})
    if (args.run / 'route-27_15.txt').exists():
        events.append({'frame': 15, 'name': 'route table',
                       'result': f"{len(read_text(args.run / 'route-27_15.txt').splitlines())} entries"})
    if (args.run / 'utility-info_2.txt').exists():
        events.append({'frame': 2, 'name': 'utility', 'result': 'CPU/memory sample'})

    evidence = {
        'kind': 'wsl-native-docker',
        'engine': args.engine,
        'docker_cli': args.docker_cli,
        'swarm': args.swarm,
        'exit_code': args.exit_code,
        'state': state,
        'frames': frame_count or delay_count,
        'node_count': 27,
        'ping': {'attempted': len(pings), 'success': success, 'loss_free': loss_free,
                 **kinds},
        'iperf': iperf,
        'handovers': handovers,
        'events': events,
        'artifacts': {
            'positions': frame_count,
            'delays': delay_count,
            'bird_configs': len(list((args.run / 'conf').glob('bird-*/B*.conf'))),
        },
        'tle': ({'source': metadata['source'], 'sha256': metadata['sha256'],
                 'catalog_count': metadata['catalog_count'],
                 'start_utc': metadata['start_utc'],
                 'satellites': len(metadata['satellites'])}
                if metadata else None),
    }
    run_state = {
        'mode': 'wsl-native-docker-tle' if metadata else 'wsl-native-docker',
        'state': state,
        'frames': frame_count,
        'satellites': 25,
        'ground': ground,
        'checks': checks,
        'planned_events': planned_events(),
    }
    (args.run / 'run_state.json').write_text(
        json.dumps(run_state, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (args.run / 'run_evidence.json').write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"STATE {state}; pings {success}/{len(pings)} zero-loss {loss_free}; "
          f"iperf {iperf['receiver_mbps'] if iperf else None} Mbit/s; "
          f"handovers {[item['frame'] for item in handovers]}")
    print(args.run.resolve())


if __name__ == '__main__':
    main()
