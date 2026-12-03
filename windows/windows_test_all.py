"""One-run official Android ARM64 reference test on Windows; no device identity changes."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time

from windows_host_check import collect

PACKAGE = 'system-images;android-36;google_apis_playstore;arm64-v8a'


def command(argv, env, timeout=60, input_text=None):
    try:
        p = subprocess.run([str(x) for x in argv], env=env, capture_output=True,
                           text=True, errors='replace', input=input_text,
                           timeout=timeout, check=False)
        return {'ok': p.returncode == 0, 'exit_code': p.returncode,
                'output': (p.stdout + '\n' + p.stderr).strip()}
    except (OSError, subprocess.TimeoutExpired) as e:
        return {'ok': False, 'output': str(e)}


def find_tool(sdk, name):
    latest = sdk / 'cmdline-tools/latest/bin' / name
    if latest.is_file():
        return latest
    candidates = sorted((sdk / 'cmdline-tools').glob('*/bin/' + name), reverse=True)
    return candidates[0] if candidates else None


def local_port_pair(env, adb):
    listing = command([adb, 'devices'], env)
    for port in range(5580, 5680, 2):
        if f'emulator-{port}' in listing['output']:
            continue
        try:
            with socket.socket() as a, socket.socket() as b:
                a.bind(('127.0.0.1', port))
                b.bind(('127.0.0.1', port + 1))
            return port
        except OSError:
            continue
    raise RuntimeError('No unused test port pair found.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdk', type=Path, default=Path.home() / 'android-sdk')
    parser.add_argument('--install-image', action='store_true',
                        help='Install the official API 36 ARM64 image if available; licenses may prompt.')
    parser.add_argument('--boot-timeout', type=int, default=600)
    args = parser.parse_args()
    if os.name != 'nt':
        parser.error('This integration test is intended for Windows.')
    if not 60 <= args.boot_timeout <= 1800:
        parser.error('Boot timeout must be between 60 and 1800 seconds.')
    sdk = args.sdk.expanduser().resolve()
    timestamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    base = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'HyperOS-AVD' / 'windows-tests' / timestamp
    base.mkdir(parents=True)
    avd_home = base / 'avd'
    avd_home.mkdir()
    env = dict(os.environ)
    env.update(ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk),
               ANDROID_AVD_HOME=str(avd_home))
    emu_dir = sdk / 'emulator'
    engine_dir = emu_dir / 'qemu/windows-x86_64'
    env['PATH'] = os.pathsep.join(map(str, [emu_dir, engine_dir, emu_dir / 'lib64',
                     emu_dir / 'lib64/qt/lib'])) + os.pathsep + env.get('PATH', '')
    # Use Android Studio's own Java if no Java configuration exists.
    if not env.get('JAVA_HOME') and not shutil.which('java'):
        studio_java = Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Android/Android Studio/jbr'
        if (studio_java / 'bin/java.exe').is_file():
            env['JAVA_HOME'] = str(studio_java)
    emulator = emu_dir / 'emulator.exe'
    arm = engine_dir / 'qemu-system-aarch64-headless.exe'
    adb = sdk / 'platform-tools/adb.exe'
    manager = find_tool(sdk, 'sdkmanager.bat')
    avdmanager = find_tool(sdk, 'avdmanager.bat')
    report = {'reference_package': PACKAGE, 'result': 'not_completed',
              'hyperos_boot_verified': False, 'google_one_login_verified': False,
              'notes': 'Official reference image only. Existing AVDs are not modified.'}
    proc = None
    serial = None
    name = 'HyperOS_Reference_' + timestamp.replace('-', '_')

    def finish(status):
        report['result'] = status

    try:
        print('[1/5] Host diagnostics', flush=True)
        report['host'] = collect(str(sdk))
        if not emulator.is_file() or not adb.is_file():
            finish('missing_android_emulator_or_adb')
            return
        if arm.is_file():
            machines = command([arm, '-qemu', '-machine', 'help'], env, 45)
            accels = command([arm, '-qemu', '-accel', 'help'], env, 45)
            report['android_arm_engine'] = {
                'machines_exit': machines.get('exit_code'),
                'ranchu_listed': bool(re.search(r'(?m)^\s*ranchu\s', machines['output'])),
                'tcg_listed': bool(re.search(r'\btcg\b', accels['output'])),
                'accelerators': accels['output'][-4000:]}
            (base / 'arm-machines.txt').write_text(machines['output'], encoding='utf-8')
        print('[2/5] Official reference image', flush=True)
        image = sdk / 'system-images/android-36/google_apis_playstore/arm64-v8a'
        if not (image / 'system.img').is_file():
            if not manager:
                finish('sdkmanager_missing')
                return
            packages = command([manager, '--sdk_root=' + str(sdk), '--list'], env, 180)
            report['package_list_ok'] = packages['ok']
            report['arm_packages'] = [s.strip() for s in packages['output'].splitlines()
                                      if 'system-images;android-36;' in s and 'arm64-v8a' in s]
            (base / 'sdk-list.txt').write_text(packages['output'], encoding='utf-8')
            if not packages['ok']:
                finish('sdkmanager_list_failed')
                return
            if not any(PACKAGE in s for s in report['arm_packages']):
                finish('required_reference_image_not_available')
                return
            if not args.install_image:
                finish('reference_image_not_installed')
                return
            if shutil.disk_usage(sdk).free < 16 * 1024**3:
                finish('less_than_16_gib_free_on_sdk_drive')
                return
            print('Installing the official image. Review any license prompt yourself.', flush=True)
            install = subprocess.run([str(manager), '--sdk_root=' + str(sdk),
                                      '--install', PACKAGE], env=env, check=False)
            report['image_install_exit'] = install.returncode
            if install.returncode or not (image / 'system.img').is_file():
                finish('reference_image_install_failed')
                return
        print('[3/5] Create independent test AVD', flush=True)
        if not avdmanager:
            finish('avdmanager_missing')
            return
        create = command([avdmanager, 'create', 'avd', '-n', name, '-k', PACKAGE,
                          '-p', str(avd_home / (name + '.avd'))], env, 120, 'no\n')
        report['avd_create'] = create
        if not create['ok']:
            finish('reference_avd_creation_failed')
            return
        print('[4/5] Boot using official emulator frontend', flush=True)
        port = local_port_pair(env, adb)
        serial = f'emulator-{port}'
        report['test_serial'] = serial
        out_path, err_path = base / 'emulator-stdout.txt', base / 'emulator-stderr.txt'
        with out_path.open('wb') as out, err_path.open('wb') as err:
            proc = subprocess.Popen([str(emulator), '-avd', name, '-port', str(port),
                    '-no-window', '-no-audio', '-no-snapshot', '-gpu', 'software',
                    '-memory', '4096', '-cores', '4'],
                    env=env, stdout=out, stderr=err)
            deadline = time.monotonic() + args.boot_timeout
            while time.monotonic() < deadline and proc.poll() is None:
                boot = command([adb, '-s', serial, 'shell', 'getprop', 'sys.boot_completed'], env, 8)
                if boot['ok'] and boot['output'].strip() == '1':
                    report['reference_boot_completed'] = True
                    report['reference_guest'] = collect(str(sdk), serial).get('existing_guest')
                    finish('official_arm64_reference_booted')
                    break
                time.sleep(5)
            else:
                finish('reference_boot_timeout' if proc.poll() is None else 'reference_emulator_exited')
        log = ''
        for path in (out_path, err_path):
            if path.exists():
                with path.open('rb') as stream:
                    stream.seek(max(0, path.stat().st_size - 65536))
                    log += stream.read().decode('utf-8', errors='replace') + '\n'
        report['emulator_log_tail'] = log[-12000:]
        report['emulator_exit'] = proc.poll()
        if re.search(r'(?i)does not support (?:the )?arm64|arm64.*(?:unsupported|not supported)', log):
            finish('official_emulator_rejects_arm64_host_combination')
    except KeyboardInterrupt:
        finish('cancelled')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        report['error'] = str(e)
        finish('test_error')
    finally:
        print('[5/5] Save report and close owned test process', flush=True)
        if proc is not None and proc.poll() is None:
            # Never send a kill to an emulator unless its console identifies our unique AVD.
            if serial:
                who = command([adb, '-s', serial, 'emu', 'avd', 'name'], env, 8)
                if who['ok'] and name in who['output'].splitlines():
                    command([adb, '-s', serial, 'emu', 'kill'], env, 8)
            if proc.poll() is None:
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        target = base / 'report.json'
        target.write_text(json.dumps(report, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
        print('RESULT:', report['result'])
        print('REPORT:', target)
        print('HyperOS boot and Google One sign-in are not verified by this reference test.')


if __name__ == '__main__':
    main()
