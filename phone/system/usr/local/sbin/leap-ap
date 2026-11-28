#!/usr/bin/python3
"""Phone-local AP supervisor. Owns only its virtual interface and NM profile."""
import argparse
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import signal
import subprocess
import threading

CONFIG = Path('/etc/leap-ap.json')
PROFILE = Path('/etc/NetworkManager/system-connections/leap-ap.nmconnection')
PROFILE_ID = 'leap-ap'
PROFILE_UUID = 'eb3c5a67-f51e-4a3f-a21d-2f729a8409f9'
STOP = threading.Event()


def call(*args, check=True, timeout=35):
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f'{args[0]} failed: {result.stdout.strip()}')
    return result


def configuration():
    config = json.loads(CONFIG.read_text())
    for key in ('parent', 'interface'):
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,15}', config[key]):
            raise ValueError(f'Invalid {key}')
    if config['parent'] == config['interface']:
        raise ValueError('AP must use a separate virtual interface')
    ssid, password = config['ssid'], config['password']
    if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32 or any(ord(c) < 32 for c in ssid):
        raise ValueError('SSID must contain 1-32 UTF-8 bytes without control characters')
    if not isinstance(password, str) or not 8 <= len(password) <= 63 or any(not 32 <= ord(c) <= 126 for c in password):
        raise ValueError('WPA2 password must contain 8-63 printable ASCII characters')
    address = ipaddress.IPv4Interface(config['address'])
    private = any(address.ip in ipaddress.ip_network(net) for net in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
    if address.network.prefixlen != 24 or address.ip != address.network.network_address + 1 or not private:
        raise ValueError('Use a private /24 subnet with gateway .1')
    if type(config['channel']) is not int or config['channel'] not in range(1, 12):
        raise ValueError('Use a 2.4 GHz channel from 1 to 11')
    return config


def keyfile_escape(value):
    return value.replace('\\', '\\\\').replace(' ', '\\s')


def profile(config):
    # Secrets stay in root-owned files, never in process arguments or logs.
    return f'''[connection]
id={PROFILE_ID}
uuid={PROFILE_UUID}
type=wifi
interface-name={config['interface']}
autoconnect=false

[wifi]
mode=ap
ssid={keyfile_escape(config['ssid'])}
band=bg
channel={config['channel']}
cloned-mac-address=preserve
powersave=2

[wifi-security]
key-mgmt=wpa-psk
proto=rsn;
pairwise=ccmp;
group=ccmp;
psk={keyfile_escape(config['password'])}

[ipv4]
method=manual
address1={config['address']}
never-default=true

[ipv6]
method=disabled
'''


def write_private(path, content):
    # Atomic replacement, including when an earlier version already exists.
    temporary = path.with_name(path.name + '.new')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(content)
    temporary.replace(path)


def claim_interface(config):
    parent, interface = config['parent'], config['interface']
    parent_phy = (Path('/sys/class/net') / parent / 'phy80211').resolve(strict=True)
    existing = Path('/sys/class/net') / interface
    if existing.exists():
        if (existing / 'phy80211').resolve(strict=True) != parent_phy:
            raise RuntimeError('AP interface belongs to another radio; refusing to replace it')
        if not PROFILE.exists() or f'uuid={PROFILE_UUID}' not in PROFILE.read_text():
            raise RuntimeError('Existing AP interface is not owned by this service')
    else:
        mac = bytearray.fromhex((Path('/sys/class/net') / parent / 'address').read_text().strip().replace(':', ''))
        mac[0] = (mac[0] | 2) & 254
        mac[-1] ^= 1
        call('iw', 'dev', parent, 'interface', 'add', interface, 'type', '__ap',
             'addr', ':'.join(f'{value:02x}' for value in mac))


def prepare(config):
    interface = config['interface']
    # NM notices new interfaces asynchronously.
    for _ in range(30):
        if STOP.is_set():
            raise InterruptedError('Stopping')
        if call('nmcli', '-g', 'GENERAL.STATE', 'device', 'show', interface, check=False).returncode == 0:
            break
        STOP.wait(.2)
    call('nmcli', 'device', 'set', interface, 'managed', 'yes')
    if PROFILE.exists() and f'uuid={PROFILE_UUID}' not in PROFILE.read_text():
        raise RuntimeError('Unrelated AP profile exists; refusing to overwrite it')
    write_private(PROFILE, profile(config))
    call('nmcli', 'connection', 'load', str(PROFILE))
    call('nmcli', '--wait', '25', 'connection', 'up', 'uuid', PROFILE_UUID, 'ifname', interface)


def dns_configuration(config):
    address = ipaddress.IPv4Interface(config['address'])
    network = address.network
    account = pwd.getpwnam('dnsmasq')
    leases = Path('/var/lib/leap-ap')
    leases.mkdir(mode=0o750, exist_ok=True)
    os.chown(leases, account.pw_uid, account.pw_gid)
    runtime = Path('/run/leap-ap')
    runtime.mkdir(mode=0o700, exist_ok=True)
    path = runtime / 'dnsmasq.conf'
    write_private(path, f'''interface={config['interface']}
listen-address={address.ip}
bind-interfaces
except-interface=lo
no-resolv
no-hosts
host-record=xiaomi-6.local,{address.ip}
dhcp-range={network.network_address + 10},{network.network_address + 100},255.255.255.0,12h
dhcp-option=option:router,{address.ip}
dhcp-option=option:dns-server,{address.ip}
dhcp-authoritative
dhcp-leasefile={leases}/dnsmasq.leases
user=dnsmasq
log-dhcp
log-facility=-
''')
    call('dnsmasq', '--test', '--conf-file=' + str(path))
    return path


def run():
    if os.geteuid() != 0:
        raise PermissionError('Run through leap-ap.service')
    config = configuration()
    with Path('/run/leap-ap.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dns = None
        owned = False
        try:
            desired = ipaddress.IPv4Interface(config['address']).network
            for device in json.loads(call('ip', '-j', '-4', 'address').stdout):
                if device['ifname'] == config['interface']:
                    continue
                for address in device.get('addr_info', []):
                    network = ipaddress.IPv4Interface(f"{address['local']}/{address['prefixlen']}").network
                    if desired.overlaps(network):
                        raise RuntimeError(f"AP subnet overlaps {device['ifname']}")
            claim_interface(config)
            owned = True
            prepare(config)
            path = dns_configuration(config)
            dns = subprocess.Popen(['dnsmasq', '--keep-in-foreground', '--conf-file=' + str(path)])
            print(f"AP ready: {config['ssid']} http://{ipaddress.IPv4Interface(config['address']).ip}:8080", flush=True)
            while not STOP.wait(2):
                if dns.poll() is not None:
                    raise RuntimeError('DHCP/DNS process exited')
                active = call('nmcli', '-g', 'GENERAL.CON-UUID', 'device', 'show', config['interface'], check=False)
                if active.returncode or active.stdout.strip() != PROFILE_UUID:
                    raise RuntimeError('AP connection lost; service will retry')
        finally:
            if dns is not None:
                dns.terminate()
                try:
                    dns.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    dns.kill()
                    dns.wait()
            # Never disconnect the parent or modify its saved router profiles.
            if owned:
                call('nmcli', '--wait', '5', 'connection', 'down', 'uuid', PROFILE_UUID, check=False, timeout=10)
                call('iw', 'dev', config['interface'], 'del', check=False, timeout=10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['run', 'check'])
    args = parser.parse_args()
    if args.action == 'check':
        config = configuration()
        print(json.dumps({key: value for key, value in config.items() if key != 'password'}, indent=2))
        return
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: STOP.set())
    run()


if __name__ == '__main__':
    main()
