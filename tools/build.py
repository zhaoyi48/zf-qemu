#!/usr/bin/env python3
"""Build Zf QEMU from maintained sources and official QEMU 11.2.0."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import json
import os

ROOT = Path(__file__).resolve().parents[1]


def host_environment():
    """Make the uv environment and Homebrew's libraries visible to configure and ninja.

    QEMU's configure looks for Python and Meson on PATH. The uv environment's
    bin directory goes first so the CPython, Meson and Ninja installed by
    ``uv sync`` win over anything else. On macOS the Homebrew prefix supplies
    the native libraries and the pkg-config directory configure does not
    search by itself.
    """
    env = dict(os.environ)
    path = env.get('PATH', '')
    prefix = None
    if sys.platform == 'darwin':
        try:
            prefix = subprocess.check_output(['brew', '--prefix'], text=True).strip()
        except (OSError, subprocess.CalledProcessError):
            prefix = None
    if prefix:
        path = os.path.join(prefix, 'bin') + os.pathsep + path
        search = [os.path.join(prefix, 'lib', 'pkgconfig'), os.path.join(prefix, 'share', 'pkgconfig')]
        if env.get('PKG_CONFIG_PATH'):
            search.append(env['PKG_CONFIG_PATH'])
        env['PKG_CONFIG_PATH'] = os.pathsep.join(search)
    if os.environ.get('VIRTUAL_ENV'):
        environment_bin = os.path.join(os.environ['VIRTUAL_ENV'], 'Scripts' if os.name == 'nt' else 'bin')
    elif sys.prefix != sys.base_prefix:
        environment_bin = os.path.dirname(sys.executable)
    else:
        environment_bin = None
    if environment_bin:
        path = environment_bin + os.pathsep + path
    env['PATH'] = path
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="official QEMU checkout; defaults to an automatic source-only clone in .cache")
    parser.add_argument("--build-dir", type=Path, help="build directory (default: .cache/build)")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--with-cocoa", action="store_true", help="build the macOS Cocoa UI (the launcher runs headless)")
    args = parser.parse_args()
    if not 1 <= args.jobs <= 64:
        parser.error("--jobs must be between 1 and 64")

    env = host_environment()
    for tool in ("meson", "ninja"):
        if not shutil.which(tool, path=env.get("PATH")):
            raise SystemExit(f"{tool} not found in PATH; run 'uv sync' first")
    source = (args.source or ROOT / '.cache/source').resolve()
    if not args.source and not source.exists():
        manifest = json.loads((ROOT / 'qemu/source-manifest.json').read_text())
        source.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['git', 'clone', '--depth', '1', '--branch', 'v' + manifest['version'],
                        manifest['upstream'], str(source)], check=True, env=env)
    subprocess.run([sys.executable, str(ROOT / "qemu/prepare_source.py"), str(source)], check=True, env=env)
    build = (args.build_dir or ROOT / '.cache/build').resolve()
    build.mkdir(parents=True, exist_ok=True)
    if not (build / "build.ninja").is_file():
        configure = [
            str(source / "configure"), "--target-list=aarch64-softmmu",
            "--enable-plugins", "--disable-werror", "--disable-pvg", "--disable-docs",
        ]
        if sys.platform == 'darwin' and not args.with_cocoa:
            # The launcher always runs with -display none, so the Cocoa UI is
            # dead weight on macOS.
            configure.append("--disable-cocoa")
        subprocess.run(configure, cwd=build, check=True, env=env)
    subprocess.run(["ninja", "-C", str(build), "-j", str(args.jobs), "qemu-system-aarch64", "qemu-img"], check=True, env=env)
    subprocess.run([str(build / "qemu-system-aarch64"), "--version"], check=True, env=env)


if __name__ == "__main__":
    main()
