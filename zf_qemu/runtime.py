"""Shared CLI/WebUI configuration, immutable-input checks, and VM launch."""
from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from .media import create_card

PACKAGE = Path(__file__).resolve().parent
EXPECTED = json.loads((PACKAGE / 'inputs.json').read_text())
LOCAL_IMAGES = frozenset({'snor_user', 'nand'})
REQUIRED = ('eg', 'loader', 'snor_user', 'li', 'mcu')
# The launcher reaches QEMU over Unix sockets and a file lock, so it needs a
# POSIX host. Windows runs it inside WSL.
SUPPORTED_PLATFORMS = ('linux', 'darwin')
# "strict" stops on any fingerprint mismatch. "warn" keeps the length check
# but reports a differing SHA256 instead of refusing to start.
FIRMWARE_CHECKS = ('strict', 'warn')
PROFILE = (
    'lens=on',
    'zf-lens-settings=50:100',
    'zf-ramdump-zeros=on', 'zf-multi-io-counter=on',
    'zf-sensorif-aux=on', 'zf-sensorif-output-config=on', 'zf-sensorif-group=on',
    'zf-sensorif-primary=on', 'zf-sensorif-source-period-ns=33333333',
    'zf-isp1a3-config=on', 'zf-isp199-config=on', 'zf-sensorif-source-stop=on',
    'zf-stream154c-empty=on', 'zf-isp192-config=on', 'zf-isp-small-config=on',
    'zf-statistics=on', 'zf-still=on',
    # No NAND image is supplied, so the RTOS's erased-NAND load overwrites
    # the pre-staged Linux window before the MASTER hand-off; reload it there.
    'li-restage=on',
)


def absolute(path):
    """Normalise a path without resolving symlinks.

    macOS keeps /var as a link to /private/var. Resolving it would add eight
    characters to every path, which is enough to push a run directory's Unix
    socket paths past the 104-byte limit the kernel accepts.
    """
    return Path(os.path.normpath(os.path.abspath(str(path))))


def default_state_dir():
    """Where runs and cards live when the configuration does not say."""
    if sys.platform == 'darwin':
        # Short on purpose: the run directory holds two Unix sockets.
        return Path.home() / 'Library' / 'Caches' / 'zf-qemu'
    state = os.environ.get('XDG_STATE_HOME')
    return (Path(state) if state else Path.home() / '.local' / 'state') / 'zf-qemu'


def identity(path):
    path = Path(path).resolve()
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return {'path': str(path), 'bytes': path.stat().st_size, 'sha256': digest.hexdigest()}


def check_input(name, path, firmware_check='strict'):
    path = Path(path)
    if not path.is_file():
        raise ValueError(f'Missing {name} input: {path}')
    if name in LOCAL_IMAGES:
        # These are user-supplied state images, not fixed firmware releases.
        with path.open('rb') as stream:
            stream.read(1)
        return {'path': str(path.resolve()), 'validation': 'readable local image'}
    expected = EXPECTED[name]
    if path.stat().st_size != expected['bytes']:
        raise ValueError(f'{name}: expected {expected["bytes"]} bytes, got {path.stat().st_size}')
    actual = identity(path)
    if actual['sha256'] == expected['sha256']:
        return actual
    if firmware_check != 'warn':
        raise ValueError(f'{name}: SHA256 mismatch; expected {expected["sha256"]}, got {actual["sha256"]}')
    # The caller asked for a report instead of a stop: the length matches,
    # but this is not the pinned firmware build.
    actual['expected_sha256'] = expected['sha256']
    actual['validation'] = 'length matched, SHA256 differs from the pinned fingerprint'
    return actual


@dataclass
class Configuration:
    inputs: dict[str, Path]
    qemu: Path
    qemu_img: Path
    state_dir: Path
    media_sources: dict[str, Path]
    firmware_check: str = 'strict'

    @classmethod
    def load(cls, path, qemu=None):
        path = absolute(Path(path).expanduser())
        data = json.loads(path.read_text(encoding='utf-8'))
        def resolve(value):
            result = Path(value).expanduser()
            if not result.is_absolute():
                result = path.parent / result
            return absolute(result)
        missing = set(REQUIRED) - set(data.get('inputs', {}))
        unknown = set(data.get('inputs', {})) - (set(EXPECTED) | LOCAL_IMAGES)
        if missing or unknown:
            raise ValueError(f'Input names: missing={sorted(missing)}, unknown={sorted(unknown)}')
        binary = resolve(qemu or data['qemu'])
        state = data.get('state_dir')
        check = data.get('firmware_check', 'strict')
        if check not in FIRMWARE_CHECKS:
            raise ValueError(f'firmware_check must be one of {FIRMWARE_CHECKS}')
        config = cls({name: resolve(value) for name, value in data['inputs'].items()},
                     binary, resolve(data['qemu_img']) if data.get('qemu_img') else binary.with_name('qemu-img'),
                     resolve(state) if state else default_state_dir(),
                     {name: resolve(value) for name, value in data.get('media', {}).items()},
                     check)
        if set(config.media_sources) - {'sd', 'microsd'}:
            raise ValueError('media supports sd and microsd only')
        return config

    @property
    def media_dir(self):
        return self.state_dir / 'media'

    def validate(self):
        if sys.platform not in SUPPORTED_PLATFORMS:
            raise ValueError('Run the launcher with Linux or macOS Python (use WSL on Windows).')
        for executable in (self.qemu, self.qemu_img):
            if not executable.is_file() or not os.access(executable, os.X_OK):
                raise ValueError(f'Executable not found: {executable}; build QEMU first')
        identities = {name: check_input(name, path, self.firmware_check)
                      for name, path in self.inputs.items()}
        for name, info in identities.items():
            if 'expected_sha256' in info:
                print(f'WARNING: {name} does not match the pinned firmware fingerprint; '
                      f'continuing because firmware_check=warn (sha256 {info["sha256"]})',
                      file=sys.stderr)
        return identities

    def ensure_media(self):
        self.media_dir.mkdir(parents=True, exist_ok=True)
        for name in ('sd', 'microsd'):
            target = self.media_dir / (name + '.raw')
            if target.exists():
                continue
            if name in self.media_sources:
                temporary = target.with_suffix('.creating')
                subprocess.run([str(self.qemu_img), 'convert', '-f', 'raw', '-O', 'raw',
                                '-S', '4k', str(self.media_sources[name]), str(temporary)], check=True)
                temporary.replace(target)
            else:
                create_card(target)

    def new_run(self):
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6]
        run = self.state_dir / 'runs' / stamp
        if len(str(run / 'qmp.sock').encode()) >= 104:
            raise ValueError('state_dir is too long for Unix sockets; choose a shorter path '
                             '(the 104-byte limit is the same on Linux and macOS)')
        run.mkdir(parents=True, exist_ok=False)
        return run

    @contextmanager
    def idle_guard(self):
        """One VM or media writer may own a state directory at a time."""
        import fcntl
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.state_dir / 'session.lock').open('a+b') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('A VM is already using this state_dir; stop it or choose a separate state_dir') from None
            yield lock

    def command(self, run, identities, sensor_input, options=()):
        """Build both frontends' command, always including the validated LI."""
        # `li-cpu3=on|off` is a private switch (never forwarded to QEMU): it
        # decides whether Linux takes the body's fourth core.
        options = list(options)
        cpu3 = os.environ.get('ZF_LI_CPU3', '')
        for option in list(options):
            if option.startswith('li-cpu3='):
                cpu3 = '1' if option.split('=', 1)[1] == 'on' else '0'
                options.remove(option)
        for path in (*self.inputs.values(), run, sensor_input):
            if any(char in str(path) for char in ',\n\r'):
                raise ValueError('Input and state paths cannot contain commas or newlines')
        machine = ['nikon-zf', 'loader=' + str(self.inputs['loader']),
                   'snor-user=' + str(self.inputs['snor_user']), 'image-in-dram=off',
                   'li-image=' + str(self.inputs['li']),
                   'mcu-image=' + str(self.inputs['mcu']), 'battery-standin=on']
        if cpu3 == '1':
            # The body asks for CPU3 as a fourth RTOS core.  Handing it to
            # Linux (cpu3-entry) starves the body: with that stand-in the
            # preview compositor never re-arms after a mode-lever change,
            # so the movie i menu never draws.  The body
            # keeps CPU3 unless ZF_LI_CPU3=1 asks for the stand-in.
            machine.append('cpu3-entry=0xa07800000')
        if 'nand' in self.inputs:
            shutil.copyfile(self.inputs['nand'], run / 'nand-working.img')
            machine.append('nand=' + str(run / 'nand-working.img'))
        extra = {}
        for option in options:
            if '=' not in option or any(char in option for char in ',\n\r'):
                raise ValueError('Machine option must be KEY=VALUE without commas or newlines')
            key, value = option.split('=', 1)
            if key in {'loader', 'snor-user', 'li-image', 'mcu-image', 'nand'}:
                raise ValueError('Firmware paths must come from validated inputs')
            extra[key] = value
        profile = dict(option.split('=', 1) for option in PROFILE)
        profile['z9-capture-raw'] = str(sensor_input)
        profile.update(extra)
        machine += [key + '=' + value for key, value in profile.items()]
        drives = []
        for name in ('sd', 'microsd'):
            overlay = run / (name + '-working.qcow2')
            subprocess.run([str(self.qemu_img), 'create', '-q', '-f', 'qcow2', '-F', 'raw',
                            '-b', str(self.media_dir / (name + '.raw')), str(overlay)], check=True)
            machine.append(f'zf-{name}-drive=zf-{name}')
            drives += ['-drive', f'if=none,id=zf-{name},format=qcow2,file={overlay}']
        command = [str(self.qemu), '-machine', ','.join(machine), '-cpu', 'cortex-a53',
                   '-smp', '4,maxcpus=5', '-bios', str(self.inputs['eg']),
                   '-serial', 'file:' + str(run / 'serial.log'), '-monitor', 'none',
                   '-display', 'none', '-nic', 'none', '-no-reboot', '-no-shutdown',
                   '-qmp', f'unix:{run}/qmp.sock,server=on,wait=off',
                   '-gdb', f'unix:{run}/gdb.sock,server=on,wait=off', *drives]
        manifest = {'inputs': identities, 'command': command,
                    'profile': 'functional Zf display/capture; synthetic battery, lens and sensor',
                    'firmware_check': self.firmware_check,
                    'camera_operations': 0}
        (run / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        return command

    def launch(self, sensor_input, options=()):
        identities = self.validate()
        with self.idle_guard() as lock:
            self.ensure_media()
            run = self.new_run()
            command = self.command(run, identities, sensor_input, options)
            with (run / 'qemu.log').open('ab') as output:
                process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT,
                                           pass_fds=(lock.fileno(),))
        return run, process
