"""Read-only Windows host and Android emulator compatibility diagnostics."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess


def run_tool(exe, *args):
    if not exe:
        return {'ok': False, 'detail': 'Not installed'}
    try:
        p = subprocess.run([str(exe), *args], capture_output=True, text=True,
                           errors='replace', timeout=20, check=False)
        output = (p.stdout + '\n' + p.stderr).strip()
        return {'ok': p.returncode == 0, 'detail': output[:4000]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {'ok': False, 'detail': str(exc)}


def sdk_root(explicit=None):
    if explicit:
        return Path(explicit).expanduser()
    candidates = [os.getenv('ANDROID_HOME'), os.getenv('ANDROID_SDK_ROOT')]
    if os.getenv('LOCALAPPDATA'):
        candidates.append(str(Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk'))
    for value in candidates:
        if value and Path(value).is_dir():
            return Path(value)
    return None


def locate(root, relative, command):
    path = root / relative if root else None
    return str(path) if path and path.is_file() else shutil.which(command)


def classify(system, machine):
    if system == 'Darwin' and machine.lower() in ('arm64', 'aarch64'):
        return 'upstream_host_supported'
    if system == 'Windows' and machine.lower() in ('amd64', 'x86_64', 'x64'):
        return 'blocked_arm64_guest_on_intel_amd'
    return 'upstream_host_unvalidated'


def collect(sdk=None, serial=None):
    system, machine = platform.system(), platform.machine()
    root = sdk_root(sdk)
    emulator = locate(root, 'emulator/emulator.exe', 'emulator')
    adb = locate(root, 'platform-tools/adb.exe', 'adb')
    qemu = shutil.which('qemu-system-aarch64')
    if not qemu and os.getenv('ProgramFiles'):
        candidate = Path(os.environ['ProgramFiles']) / 'qemu/qemu-system-aarch64.exe'
        if candidate.is_file():
            qemu = str(candidate)
    engines = []
    if root:
        engines = sorted(p.name for p in (root / 'emulator/qemu').glob('**/qemu-system-*') if p.is_file())
    disk_root = root if root and root.exists() else Path.home()
    result = {
        'host': {'system': system, 'architecture': machine, 'logical_cpus': os.cpu_count(),
                 'free_disk_gib': round(shutil.disk_usage(disk_root).free / 1024**3, 1)},
        'hyperos_status': classify(system, machine),
        'sdk_found': bool(root and root.is_dir()),
        'sdk_engines': engines,
        'emulator_version': run_tool(emulator, '-version'),
        'emulator_acceleration': run_tool(emulator, '-accel-check'),
        'adb_version': run_tool(adb, 'version'),
        'standalone_arm_qemu': run_tool(qemu, '--version'),
        'standalone_arm_qemu_machines': run_tool(qemu, '-machine', 'help'),
        'note': 'QEMU presence and acceleration checks do not establish HyperOS boot compatibility.'
    }
    if serial:
        if not re.fullmatch(r'emulator-[0-9]{4,5}', serial):
            raise ValueError('Use an explicit local emulator serial, e.g. emulator-5554.')
        state = run_tool(adb, '-s', serial, 'get-state')
        guest = {'state': state}
        if state['ok'] and state['detail'] == 'device':
            guest['boot'] = run_tool(adb, '-s', serial, 'shell', 'getprop', 'sys.boot_completed')
            guest['abi'] = run_tool(adb, '-s', serial, 'shell', 'getprop', 'ro.product.cpu.abi')
            for name, package in [('play_services', 'com.google.android.gms'),
                                  ('play_store', 'com.android.vending'),
                                  ('google_one', 'com.google.android.apps.subscriptions.red')]:
                status = run_tool(adb, '-s', serial, 'shell', 'pm', 'path', package)
                guest[name] = status['ok'] and any(line.startswith('package:') for line in status['detail'].splitlines())
        result['existing_guest'] = guest
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdk', help='Android SDK directory')
    parser.add_argument('--serial', help='Optional existing local emulator serial')
    parser.add_argument('--output', type=Path, help='Optional JSON report file')
    args = parser.parse_args()
    try:
        result = collect(args.sdk, args.serial)
    except (OSError, ValueError) as exc:
        parser.exit(2, f'Check failed: {exc}\n')
    report = json.dumps(result, indent=2, ensure_ascii=True)
    print(report)
    if args.output:
        # Never overwrite an existing report or project file.
        with args.output.open('x', encoding='utf-8') as stream:
            stream.write(report + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
