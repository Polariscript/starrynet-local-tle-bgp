"""Run a StarryNet topology directly on Docker Desktop without Swarm or SSH."""
import argparse
import ipaddress
import json
import random
import re
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

KEY = 'org.starrynet.desktop.run'
IMAGE = 'starrynet-desktop-node:local'
ROOT = Path(__file__).resolve().parents[1]


def docker(*args, data=None, check=True, timeout=30):
    # The Linux parser requires LF; Windows's text-mode stdin would insert CRLF.
    p = subprocess.run(['docker', '--context', 'desktop-linux', *map(str, args)],
                       input=None if data is None else data.encode('utf-8'),
                       capture_output=True, timeout=timeout)
    p.stdout = p.stdout.decode('utf-8', errors='replace')
    p.stderr = p.stderr.decode('utf-8', errors='replace')
    if check:
        p.check_returncode()
    return p


def call(*args, **kwargs):
    try:
        return docker(*args, **kwargs).stdout.strip()
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"{' '.join(map(str,args))}: {e.stderr.strip() or e.stdout.strip()}") from e


def owned(kind, run_id):
    args = ('-a',) if kind == 'container' else ()
    return call(kind, 'ls', *args, '-q', '--filter', f'label={KEY}={run_id}').splitlines()


def cleanup(run_id):
    if not re.fullmatch(r'stn-[0-9a-f]{12}', run_id):
        raise ValueError('Expected an exact StarryNet run ID (stn- plus 12 hex characters)')
    containers, networks = owned('container', run_id), owned('network', run_id)
    if containers:
        call('container', 'rm', '-f', *containers)
    if networks:
        call('network', 'rm', *networks)
    if owned('container', run_id) or owned('network', run_id):
        raise RuntimeError('Owned resources remain after cleanup.')
    print(f'CLEANUP {run_id}: containers={len(containers)} networks={len(networks)}', flush=True)


def select_pool(existing):
    for text in ('198.18.0.0/21', '198.18.16.0/21', '10.243.128.0/21'):
        pool = ipaddress.ip_network(text)
        if not any(net.version == 4 and pool.overlaps(net) for net in existing):
            return pool
    raise RuntimeError('All candidate private lab address ranges overlap existing Docker networks.')


def edge_matrix(path, frames, nodes):
    result = []
    for index in range(1, frames + 1):
        matrix = np.loadtxt(path / 'delay' / f'{index}.txt', delimiter=',', ndmin=2)
        if (matrix.shape != (nodes, nodes) or not np.isfinite(matrix).all() or
                not np.array_equal(matrix, matrix.T) or np.any(matrix < 0) or np.diag(matrix).any()):
            raise ValueError(f'Invalid delay matrix at frame {index}')
        a, b = np.where(np.triu(matrix, 1) > 0)
        result.append({(int(i) + 1, int(j) + 1): float(matrix[i, j]) for i, j in zip(a, b)})
    return result


def bird_conf(address, peers):
    links = '\n'.join(f'        interface "sl{peer}" {{ type ptmp; strict nonbroadcast yes; '
                      f'hello 1; dead 4; poll 1; neighbors {{ {peer_ip}; }}; }};'
                      for peer, peer_ip in peers)
    return f"""router id {address};
log stderr all;
protocol device {{ scan time 1; }}
protocol kernel {{ ipv4 {{ import none; export where source ~ [RTS_OSPF, RTS_OSPF_IA, RTS_OSPF_EXT1, RTS_OSPF_EXT2]; }}; }}
protocol ospf v2 stn_ospf {{
    tick 1;
    ipv4 {{ import all; }};
    area 0 {{
        interface "lo" {{ stub yes; }};
{links}
    }};
}}
"""


class DesktopRun:
    def __init__(self, path, image, smoke):
        self.path, self.image, self.smoke = path, image, smoke
        self.run_id = 'stn-' + uuid.uuid4().hex[:12]
        self.label = f'{KEY}={self.run_id}'
        self.state = json.loads((path / 'run_state.json').read_text(encoding='utf-8'))
        self.sats = self.state['satellites']
        self.total = self.sats + len(self.state['ground'])
        conf = json.loads((ROOT / 'config.local.json').read_text(encoding='utf-8'))
        self.rates = (conf['satellite link bandwidth ("X" Gbps)'], conf['sat-ground bandwidth ("X" Gbps)'])
        self.losses = (conf['satellite link loss ("X"% )'], conf['sat-ground loss ("X"% )'])
        self.interval = conf['update_time (s)']
        self.frames = edge_matrix(path, self.state['frames'], self.total)
        self.nodes = list(range(1, self.total + 1)) if not smoke else [1, 2, 3]
        if smoke:
            self.frames = [{k: v for k, v in self.frames[0].items() if set(k) <= set(self.nodes)}]
        all_edges = sorted(set().union(*self.frames))
        if len(all_edges) > 191:
            raise ValueError('Too many edges for the current local /21 address plan')
        self.link_index = {edge: i for i, edge in enumerate(all_edges)}
        self.active, self.damaged = {}, set()
        self.events, self.pings = [], []
        self.receipt = path / ('desktop_smoke.json' if smoke else 'desktop_run.json')
        self.output = path / ('desktop-smoke' if smoke else 'desktop-evidence')
        self.output.mkdir(exist_ok=True)
        self.pool = None
        self.workers = ThreadPoolExecutor(max_workers=6)

    def event(self, frame, name, result):
        self.events.append({'frame': frame, 'name': name, 'result': result})
        print(f'F{frame:03d} {name}: {result}', flush=True)

    def save(self, state, **extra):
        data = {'id': self.run_id, 'mode': 'docker-desktop', 'state': state,
                'node_count': len(self.nodes), 'active_links': len(self.active),
                'events': self.events, **extra}
        temporary = self.receipt.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        temporary.replace(self.receipt)

    def node(self, i):
        return f'{self.run_id}-n{i}'

    def ip(self, i):
        return str(self.pool.network_address + i)

    def net(self, edge):
        return f'{self.run_id}-e{edge[0]}-{edge[1]}'

    def link_address(self, edge, node):
        base = self.pool.network_address + 512 + self.link_index[edge] * 8
        return str(base + 2 + int(node == edge[1]))

    def exe(self, i, *cmd, **kw):
        return call('exec', self.node(i), *cmd, **kw)

    def reserve(self):
        if call('info', '--format', '{{.OSType}}') != 'linux':
            raise RuntimeError('Docker Desktop Linux Engine is required.')
        call('image', 'inspect', '--format', '{{.Id}}', self.image)
        ids = call('network', 'ls', '-q').splitlines()
        networks = json.loads(call('network', 'inspect', *ids)) if ids else []
        cidrs = [ipaddress.ip_network(row['Subnet']) for net in networks
                 for row in (net['IPAM']['Config'] or []) if row.get('Subnet')]
        self.pool = select_pool(cidrs)

    def create_node(self, i, bootstrap):
        call('run', '-d', '--name', self.node(i), '--label', self.label, '--network', bootstrap,
             '--cap-drop', 'ALL', '--cap-add', 'NET_ADMIN', '--cap-add', 'NET_RAW',
             '--sysctl', 'net.ipv4.ip_forward=1', '--sysctl', 'net.ipv4.conf.all.rp_filter=0',
             self.image)
        self.exe(i, 'sh', '-ec', f'ip link set eth0 down; ip addr add {self.ip(i)}/32 dev lo')

    def start_bird(self, i):
        peers = [(edge[1] if edge[0] == i else edge[0],
                  self.link_address(edge, edge[1] if edge[0] == i else edge[0]))
                 for edge in self.link_index if i in edge]
        call('exec', '-i', self.node(i), 'sh', '-ec',
             'cat > /tmp/stn.conf; bird -p -c /tmp/stn.conf; bird -c /tmp/stn.conf -s /tmp/stn.ctl -P /tmp/stn.pid',
             data=bird_conf(self.ip(i), peers))

    def set_qdisc(self, edge, ms):
        typ = int(edge[1] > self.sats)
        for node, peer in (edge, edge[::-1]):
            loss = 100 if node in self.damaged else self.losses[typ]
            self.exe(node, 'tc', 'qdisc', 'replace', 'dev', f'sl{peer}', 'root', 'netem',
                     'delay', f'{ms:.2f}ms', 'loss', f'{loss}%', 'rate', f'{self.rates[typ]}gbit')

    def create_edge(self, edge, ms):
        base = self.pool.network_address + 512 + self.link_index[edge] * 8
        # Docker's --internal bridge filters traffic addressed outside its /29,
        # including routed loopback-to-loopback packets. Disable NAT instead,
        # and remove container default routes after every interface change.
        call('network', 'create', '--opt', 'com.docker.network.bridge.enable_ip_masquerade=false',
             '--label', self.label, '--subnet', f'{base}/29', self.net(edge))
        for node, peer in (edge, edge[::-1]):
            call('network', 'connect', '--ip', self.link_address(edge, node),
                 '--driver-opt', f'com.docker.network.endpoint.ifname=sl{peer}',
                 '--driver-opt', 'com.docker.network.endpoint.sysctls=net.ipv4.conf.IFNAME.rp_filter=0',
                 self.net(edge), self.node(node))
        self.set_qdisc(edge, ms)

    def update(self, target, delays):
        removed = sorted(self.active.keys() - target.keys())
        for edge in removed:
            for node in edge:
                call('network', 'disconnect', self.net(edge), self.node(node))
            call('network', 'rm', self.net(edge))
            del self.active[edge]
        new = sorted(target.keys() - self.active.keys())
        list(self.workers.map(lambda edge: self.create_edge(edge, target[edge]), new))
        self.active.update((edge, target[edge]) for edge in new)
        affected = sorted({i for edge in removed + new for i in edge})
        list(self.workers.map(lambda i: self.exe(i, 'sh', '-c',
                              'while ip -4 route del default 2>/dev/null; do :; done'), affected))
        if delays:
            change = [(edge, target[edge]) for edge in self.active if self.active[edge] != target[edge]]
            list(self.workers.map(lambda pair: self.set_qdisc(*pair), change))
            self.active.update(change)

    def probe(self, a, b, filename, count=2):
        p = docker('exec', self.node(a), 'ping', '-n', '-I', self.ip(a), '-c', count, '-W', '2',
                   self.ip(b), check=False, timeout=10)
        (self.output / filename).write_text(p.stdout + p.stderr, encoding='utf-8')
        summary = next((line for line in p.stdout.splitlines() if 'packet loss' in line), p.stderr.strip())
        return p.returncode, summary

    def startup(self):
        self.reserve()
        base = self.pool.network_address + 256
        bootstrap = f'{self.run_id}-bootstrap'
        call('network', 'create', '--internal', '--label', self.label, '--subnet', f'{base}/26', bootstrap)
        list(self.workers.map(lambda i: self.create_node(i, bootstrap), self.nodes))
        self.event(1, 'nodes', f'{len(self.nodes)} Docker containers')
        self.update(self.frames[0], False)
        self.event(1, 'links', f'{len(self.active)} link bridges with tc/netem')
        list(self.workers.map(self.start_bird, self.nodes))
        a, b = (1, 3) if self.smoke else (self.sats + 1, self.sats + 2)
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            route = docker('exec', self.node(a), 'ip', '-4', 'route', 'get', self.ip(b), check=False)
            if route.returncode == 0 and ' via ' in route.stdout:
                code, result = self.probe(a, b, 'initial-ping.txt', count=3)
                if code == 0:
                    neighbors = self.exe(a, 'birdc', '-s', '/tmp/stn.ctl', 'show', 'ospf', 'neighbors')
                    (self.output / 'initial-neighbors.txt').write_text(neighbors + '\n', encoding='utf-8')
                    (self.output / 'initial-route.txt').write_text(route.stdout, encoding='utf-8')
                    self.event(1, 'OSPF', f'FIB route {a}→{b}; {result}')
                    self.save('running')
                    return
            time.sleep(1)
        checks = []
        for node in self.nodes[:3]:
            for cmd in (('ip', '-4', 'route', 'show'), ('tc', '-s', 'qdisc', 'show'),
                        ('birdc', '-s', '/tmp/stn.ctl', 'show', 'ospf', 'neighbors')):
                p = docker('exec', self.node(node), *cmd, check=False)
                checks.append(f'{node}: {" ".join(cmd)}\n{p.stdout}{p.stderr}')
        (self.output / 'startup-failed.txt').write_text('\n'.join(checks), encoding='utf-8')
        raise RuntimeError(f'No verified OSPF multi-hop ping between {a} and {b} in 40 seconds.')

    def perf(self):
        call('exec', '-d', self.node(14), 'iperf3', '-s', '-1', '-B', self.ip(14))
        time.sleep(.5)
        p = docker('exec', self.node(13), 'iperf3', '-c', self.ip(14), '-B', self.ip(13),
                   '-t', 2, '-J', check=False, timeout=20)
        (self.output / 'iperf-f004.json').write_text(p.stdout + p.stderr, encoding='utf-8')
        result = json.loads(p.stdout) if p.stdout.strip() else {}
        if p.returncode:
            return False, result.get('error', p.stderr.strip())
        return True, round(result['end']['sum_received']['bits_per_second'] / 1e6, 3)

    def replay(self):
        futures = []
        tick = time.monotonic()
        self.save('running')
        for f, target in enumerate(self.frames[1:], start=2):
            time.sleep(max(0, tick + f - 1 - time.monotonic()))
            if self.active.keys() != target.keys():
                add = sorted(target.keys() - self.active.keys())
                rem = sorted(self.active.keys() - target.keys())
                self.update(target, False)
                self.event(f, 'handover', {'add': add, 'remove': rem})
            if f % self.interval == 0:
                self.update(target, True)
            if f == 2:
                stats = call('stats', '--no-stream', '--format', '{{.Name}} {{.CPUPerc}} {{.MemUsage}}',
                             self.node(1), self.node(26))
                (self.output / 'utility-f002.txt').write_text(stats + '\n', encoding='utf-8')
                self.event(f, 'utility', '2 Docker node resource samples')
            if f == 3 or 35 <= f < 80:
                a, b = (13, 14) if f == 3 else (26, 27)
                futures.append((f, 'ping', self.workers.submit(self.probe, a, b, f'ping-f{f:03d}.txt')))
            if f == 4:
                futures.append((f, 'iPerf3', self.workers.submit(self.perf)))
            if f in (5, 10):
                if f == 5:
                    self.damaged = set(random.Random(42).sample(range(1, self.sats + 1), int(self.sats * .30)))
                    affected = self.damaged
                else:
                    affected = self.damaged.copy()
                    self.damaged.clear()
                links = [(edge, ms) for edge, ms in self.active.items() if affected.intersection(edge)]
                list(self.workers.map(lambda item: self.set_qdisc(*item), links))
                self.event(f, 'damage' if f == 5 else 'recovery', sorted(affected))
            if f == 15:
                route = self.exe(27, 'ip', '-4', 'route', 'show')
                (self.output / 'route-f015.txt').write_text(route + '\n', encoding='utf-8')
                self.event(f, 'route table', f'{len(route.splitlines())} entries for node 27')
            if f == 20:
                # Affect originated traffic only, so transit OSPF traffic cannot form a policy loop.
                self.exe(1, 'ip', 'route', 'replace', self.ip(27) + '/32', 'via',
                         self.link_address((1, 2), 2), 'dev', 'sl2', 'table', '101')
                self.exe(1, 'ip', 'rule', 'add', 'from', self.ip(1) + '/32', 'to',
                         self.ip(27) + '/32', 'lookup', '101', 'priority', '1000')
                self.event(f, 'next-hop', '1→2 toward 27 for locally sourced packets')
        for frame, typ, task in futures:
            verdict = task.result()
            self.event(frame, typ, list(verdict))
        ping_count = sum(e['name'] == 'ping' and e['result'][0] == 0 for e in self.events)
        perf_ok = any(e['name'] == 'iPerf3' and e['result'][0] for e in self.events)
        if not ping_count or not perf_ok:
            raise RuntimeError(f'Replay probes incomplete: successful pings={ping_count}, iPerf successful={perf_ok}')
        return dict(ping_success=ping_count, iperf_ok=perf_ok,
                    handovers=sum(e['name'] == 'handover' for e in self.events))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('topology', type=Path, nargs='?')
    p.add_argument('--image', default=IMAGE)
    p.add_argument('--smoke', action='store_true', help='Test a three-node slice with multi-hop OSPF')
    p.add_argument('--keep', action='store_true', help='Keep this run’s resources after a successful full replay')
    p.add_argument('--cleanup', metavar='EXACT_RUN_ID')
    a = p.parse_args()
    if a.cleanup:
        cleanup(a.cleanup)
        return
    if not a.topology or (a.smoke and a.keep):
        p.error('Specify a topology directory; --keep applies to the full replay only.')
    run = DesktopRun(a.topology, a.image, a.smoke)
    print(f'RUN_ID={run.run_id}', flush=True)
    keep = False
    try:
        run.startup()
        result = {} if a.smoke else run.replay()
        keep = a.keep
        run.save('completed', kept=keep, **result)
        print(f'VERIFIED {run.run_id}: {result}; receipt={run.receipt}', flush=True)
    except BaseException as exc:
        run.save('failed', error=str(exc))
        raise
    finally:
        run.workers.shutdown(wait=True)
        if not keep:
            cleanup(run.run_id)


if __name__ == '__main__':
    main()
