"""Generate eBGP configurations from the live StarryNet container interfaces.

The OSPF generator in ``sn_observer.py`` stays untouched.  This module is only
imported when ``Intra-AS routing`` is BGP.  It runs after ``create_links()`` so
the interface names and addresses assigned by ``sn_orchestrater.py`` can be
read back instead of being duplicated here.
"""
import json
import re
from pathlib import Path

from starrynet.sn_utils import sn_remote_cmd

ASN_BASE = 65000
ADDRESS_RE = re.compile(r'^\d+:\s+(\S+)\s+inet\s+([0-9.]+)/\d+')
IFACE_RE = re.compile(r'^B(\d+)-eth(\d+)$')


def _read_interfaces(remote_ssh, node_count):
    command = ("for i in $(seq 1 %d); do echo __STN_NODE__$i; "
               "docker exec ovs_container_$i ip -4 -o addr show; done"
               % node_count)
    output = sn_remote_cmd(remote_ssh, command)
    addresses = {index: {} for index in range(1, node_count + 1)}
    current = None
    for raw in output:
        line = raw.strip()
        if line.startswith('__STN_NODE__'):
            current = int(line.rsplit('__', 1)[-1])
            continue
        if current is None:
            continue
        match = ADDRESS_RE.match(line)
        if not match:
            continue
        interface, address = match.group(1), match.group(2)
        if interface in ('lo', 'eth0'):
            continue
        addresses[current][interface] = address
    empty = [index for index, values in addresses.items() if not values]
    if empty:
        raise RuntimeError('No IPv4 interface found for container(s): ' + str(empty))
    return addresses


def _peer_map(addresses, satellite_count, ground_count):
    node_count = satellite_count + ground_count
    peers = {index: {} for index in range(1, node_count + 1)}
    for node, interfaces in addresses.items():
        for interface in interfaces:
            match = IFACE_RE.match(interface)
            if not match:
                continue
            peer = int(match.group(2))
            if peer == node:
                continue
            peer_interface = f'B{peer}-eth{node}'
            peer_ip = addresses.get(peer, {}).get(peer_interface)
            if peer_ip is None:
                raise RuntimeError(
                    f'Interface {interface} on node {node} has no matching '
                    f'{peer_interface} on node {peer}')
            previous = peers[node].get(peer)
            if previous is not None and previous != peer_ip:
                raise RuntimeError(
                    f'Conflicting peer address for {node}->{peer}: '
                    f'{previous} vs {peer_ip}')
            peers[node][peer] = peer_ip

    # Ground links can appear or disappear at a handover.  Configure every
    # possible satellite-GS session up front so a new GSL can start BGP without
    # regenerating the running configuration.
    for satellite in range(1, satellite_count + 1):
        for ground in range(satellite_count + 1, node_count + 1):
            offset = ground - satellite_count
            satellite_ip = f'9.{offset}.{satellite}.50'
            ground_ip = f'9.{offset}.{satellite}.60'
            peers[satellite].setdefault(ground, ground_ip)
            peers[ground].setdefault(satellite, satellite_ip)
    return peers


def _prefixes(node, interfaces, satellite_count, ground_count):
    node_count = satellite_count + ground_count
    result = set(interfaces.values())
    if node <= satellite_count:
        for ground in range(satellite_count + 1, node_count + 1):
            offset = ground - satellite_count
            result.add(f'9.{offset}.{node}.50')
    else:
        for satellite in range(1, satellite_count + 1):
            offset = node - satellite_count
            result.add(f'9.{offset}.{satellite}.60')
    return sorted(result)


def _node_config(node, peers, prefixes):
    asn = ASN_BASE + node
    lines = [
        'log "/var/log/bird.log" { debug, trace, info, remote, warning, error, auth, fatal, bug };',
        'debug protocols all;',
        'router id 10.255.0.%d;' % node,
        'protocol device { scan time 1; }',
        'protocol kernel {',
        '    ipv4 {',
        '        import all;',
        '        export filter { if source = RTS_BGP then accept; reject; };',
        '    };',
        '}',
        'protocol static {',
        '    ipv4;',
    ]
    for prefix in prefixes:
        lines.append('    route %s/32 reject;' % prefix)
    lines.append('}')
    for peer in sorted(peers):
        lines.extend([
            'protocol bgp peer_%d {' % peer,
            '    local as %d;' % asn,
            '    neighbor %s as %d;' % (peers[peer], ASN_BASE + peer),
            '    ipv4 { import all; export all; };',
            '    hold time 9;',
            '    keepalive time 3;',
            '    connect delay time 1;',
            '    connect retry time 1;',
            '}',
        ])
    return '\n'.join(lines) + '\n'


def generate_bgp_configs(configuration_file_path, file_path, remote_ssh,
                         remote_ftp, satellite_count, ground_count):
    node_count = satellite_count + ground_count
    addresses = _read_interfaces(remote_ssh, node_count)
    peers = _peer_map(addresses, satellite_count, ground_count)
    conf_dir = (Path(configuration_file_path) / file_path / 'conf' /
                f'bird-{satellite_count}-{ground_count}')
    conf_dir.mkdir(parents=True, exist_ok=True)
    remote_dir = f'{file_path}/conf/bird-{satellite_count}-{ground_count}'
    metadata = {'protocol': 'BGP', 'asn_base': ASN_BASE, 'nodes': {}}
    for node in range(1, node_count + 1):
        prefixes = _prefixes(node, addresses[node], satellite_count, ground_count)
        text = _node_config(node, peers[node], prefixes)
        local_path = conf_dir / f'B{node}.conf'
        with open(local_path, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(text)
        remote_ftp.put(str(local_path), f'{remote_dir}/B{node}.conf')
        metadata['nodes'][str(node)] = {
            'asn': ASN_BASE + node,
            'router_id': '10.255.0.%d' % node,
            'peers': {str(peer): ip for peer, ip in sorted(peers[node].items())},
            'prefixes': prefixes,
        }
    (conf_dir / 'bgp_metadata.json').write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8')
    print('BGP configuration: %d nodes, ASN base %d, %d sessions (%d endpoints).' %
          (node_count, ASN_BASE, sum(len(values) for values in peers.values()) // 2,
           sum(len(values) for values in peers.values())))
    return metadata
