# Nikon Zf QEMU

An experimental Nikon Zf C3.01 machine model, with a command-line launcher and an interactive browser console. Built on official QEMU 11.2.0, with maintained EXPEED 7 device sources derived from WonderLantern's Z9, Z6III and ZR work.

**Source only.** Nikon firmware, EG/EX/LI payloads, flash/NAND dumps, keys, calibration, personal images, runtime logs and private research records are excluded. You provide compatible inputs locally; fixed firmware components are checked by size and SHA256, while local state images are checked only for existence and readability. The launcher never downloads firmware or accesses a physical camera.

![Zf QEMU WebUI with the synthetic sensor test chart](docs/images/webui.png)

WebUI example with adjustable lens inputs (35 mm, f/1.4), the native segment top display, and camera controls. The synthetic chart enters the sensor model; the guest renders its own controls and overlays. Runtime logs are collapsed in this screenshot.

## Display examples

These emulator display examples show the guest's own overlays. They are display outputs, not sensor input fixtures or photographs captured by a physical camera. The default color bars and checkerboard are generated automatically; no separate image download is needed.

EVF output with the synthetic color-bar/checkerboard input:

![EVF output with color bars, checkerboard and native overlays](docs/images/demo-evf-chart.png)

LCD output with a custom image supplied to the sensor input:

![LCD output with a custom sensor image and native overlays](docs/images/demo-lcd-custom.png)

LCD overlays over a black background (OSD-only example):

![LCD native overlays over a black background](docs/images/demo-lcd-osd.png)

## Build and install

The verified host in this branch is **macOS on Apple Silicon**. Linux (including WSL) uses the same `uv` environment and `tools/build.py` flow; detailed requirements and troubleshooting are in [docs/build.md](docs/build.md).

Prerequisites:

- Git and a C/C++ toolchain (`xcode-select --install` on macOS; distribution build tools on Linux).
- [uv](https://docs.astral.sh/uv/), which provisions CPython 3.12, Pillow, Meson and Ninja into the ignored `.venv` directory from `pyproject.toml`, `.python-version` and `uv.lock`. QEMU's configure requires Python 3.12 or newer, so no system Python, pip or separate Meson/Ninja packages are needed.
- `pkg-config`, GLib, pixman, libjpeg, x264 and x265 development files.

macOS (Homebrew):

```sh
xcode-select --install
brew install uv pkgconf glib pixman jpeg-turbo x264 x265
git clone https://github.com/zhaoyi48/zf-qemu.git
cd zf-qemu
uv sync
uv run python tools/build.py --jobs "$(sysctl -n hw.ncpu)"
```

`tools/build.py` places the uv environment's `bin` directory (and on macOS the Homebrew prefix) at the front of `PATH`, and adds Homebrew's `pkgconfig` directories to `PKG_CONFIG_PATH`, so QEMU's configure finds the uv-managed Python and Meson first. The build tool obtains official QEMU source only, verifies its pinned revision, installs this repository's maintained model files, and builds both `qemu-system-aarch64` and `qemu-img` in `.cache/build`. The launcher runs headless (`-display none`), so macOS builds skip the Cocoa UI unless `--with-cocoa` is passed. For an offline or existing official checkout, pass `--source /path/to/qemu`.

On Linux/WSL install the equivalent native packages (for Debian/Ubuntu: `git build-essential pkg-config libglib2.0-dev libpixman-1-dev libjpeg-dev libx264-dev libx265-dev`, plus `uv`), then run the same `uv sync` and `uv run python tools/build.py` commands.

## Configure your local inputs

Copy `config.example.json` to a local configuration outside the public source tree. Fill in the executable, input and state paths; a typical `qemu` value is the absolute path of `.cache/build/qemu-system-aarch64`. Relative paths resolve against the configuration file. Fixed firmware sizes/hashes and local-image requirements are described in [input requirements](docs/inputs.md); `zf_qemu/inputs.json` contains fixed firmware fingerprints only.

```sh
uv run python -m zf_qemu verify --config /path/to/local-config.json
```

The four fixed firmware components, including LI, and a local `snor_user` image are required. An initialized local `nand` template is optional; without it the shared profile uses the model's default NAND initialization and reloads the provided LI after the RTOS MASTER hand-off (`li-restage=on`). Neither local image is pinned to an individual file's size or SHA256. Firmware mismatches stop startup with an error; the launcher does not patch, decrypt or repair inputs. A configuration may set `"firmware_check": "warn"` to report a differing firmware SHA256 instead of stopping; the length check and the missing-file check still apply. Fresh, empty FAT32 cards and a synthetic 6048 × 4032 RGGB test frame are generated locally.

## Run

Both modes share exactly the same input checks and VM profile:

```sh
# Command line; Ctrl+C stops the VM. No default session time limit.
uv run python -m zf_qemu run --config /path/to/local-config.json

# Optional bounded CLI session
uv run python -m zf_qemu run --config /path/to/local-config.json --seconds 120

# Browser console, bound to localhost only
uv run python -m zf_qemu web --config /path/to/local-config.json --port 8766
```

Open `http://127.0.0.1:8766/` for the WebUI. It includes LCD/EVF output with on-demand frame capture up to 30 FPS (unchanged frames are not re-snapshotted and blank panels are skipped), a segment top display, native button/dial inputs, persistent selectors, Fn hold/lock, LED readouts, local SD/microSD uploads, and custom sensor test images. Disabled controls identify unfinished model features. Stop the VM before copying files to a card. Changing sensor images restarts the running VM because the source is loaded at startup. The page polls small JSON state from `/api/state` and loads PNG frames from `/api/frame/lcd.png` / `/api/frame/evf.png` only when the frame version changes.

The shared profile deliberately uses functional sensor/ISP models and synthetic battery/lens behavior. With the default profile a synthetic boot reaches the Linux BusyBox shell and renders LCD frames on macOS Apple Silicon. It does not establish physical-camera fidelity, optical quality, every Linux service or working video recording. Read [verification limits](docs/verification-status.md) before interpreting results.

## Develop and test

Edit the actual sources in `qemu/hw`, `qemu/include`, `qemu/target` and `qemu/configs`. Rebuild with `tools/build.py`; there is no research patch-generator chain. Python launch/UI code lives in `zf_qemu/`.

```sh
git worktree add -b codex/my-change ../zf-qemu-my-change main
uv run python tests/run_contracts.py
uv run python -m unittest discover -s tests -p 'test_*.py'
uv run python tests/check_release_tree.py .
```

Each worktree has its own ignored build cache. Keep configuration, firmware, state and test outputs outside commits. Publish with `git archive`, which excludes untracked inputs and build caches.

## License and acknowledgements

Zf-authored model sources use GPL-2.0-or-later. Upstream and imported components retain their licenses and copyright notices. See [COPYING](COPYING), [QEMU licensing](LICENSES/QEMU-LICENSE.txt) and [NOTICE.md](NOTICE.md).

Thanks to [WonderLantern/z9-qemu](https://github.com/WonderLantern/z9-qemu), [WonderLantern/z63-qemu](https://github.com/WonderLantern/z63-qemu) and [WonderLantern/zr-qemu](https://github.com/WonderLantern/zr-qemu) for their shared EXPEED 7 model work. This project is independent and is not affiliated with or endorsed by Nikon Corporation.

中文安装与运行说明见 [docs/usage.zh-CN.md](docs/usage.zh-CN.md)。
