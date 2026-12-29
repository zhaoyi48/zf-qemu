# Build and installation

The upstream base is **official QEMU 11.2.0**, commit `88504569ca0b866453260fbc01f7990bbbf40b47`. The annotated tag object is different from the commit; the integrator checks the commit.

The verified installation host for this branch is **macOS on Apple Silicon** (Apple Command Line Tools + Homebrew + uv). Linux and WSL use the same `uv` environment and build script.

## Requirements

| Requirement | Notes |
| --- | --- |
| Git | Used to clone the pinned official QEMU source when `--source` is not given. |
| C/C++ toolchain | `xcode-select --install` on macOS; Clang/GCC and `make` on Linux. |
| [uv](https://docs.astral.sh/uv/) | Manages CPython 3.12, Pillow, Meson >= 1.6.0 and Ninja into `.venv` from `pyproject.toml`, `.python-version` and `uv.lock`. |
| `pkg-config` | Locates GLib, pixman and codec libraries during QEMU configure. |
| Native libraries | GLib, pixman, libjpeg, x264 and x265 development files. |

QEMU's configure requires Python 3.12 or newer. `uv run` executes inside `.venv`, and `tools/build.py` puts `.venv/bin` first on `PATH` for configure and Ninja, so no system Python, pip, Meson or Ninja installation is needed.

## Quick start on macOS (Apple Silicon)

```sh
# One-time prerequisites
xcode-select --install
brew install uv pkgconf glib pixman jpeg-turbo x264 x265

# Clone and prepare the Python environment
git clone https://github.com/zhaoyi48/zf-qemu.git
cd zf-qemu
uv sync

# Configure (first run only) and build
uv run python tools/build.py --jobs "$(sysctl -n hw.ncpu)"
```

Outputs:

- `.cache/build/qemu-system-aarch64` — the emulator used by `zf_qemu`.
- `.cache/build/qemu-img` — used to create writable card overlays.
- `.cache/source/` — official QEMU 11.2.0 source with this repository's maintained model files installed over it. Both `.cache` paths are ignored and recreated per worktree.

On macOS, `tools/build.py` queries `brew --prefix`, prepends its `bin` directory to `PATH`, and adds `lib/pkgconfig` and `share/pkgconfig` to `PKG_CONFIG_PATH` before running configure and ninja. The launcher always runs with `-display none`, so `--disable-cocoa` is applied by default; pass `--with-cocoa` if you want the QEMU Cocoa window.

## Quick start on Linux / WSL

Install Git, a C/C++ toolchain, `pkg-config`, GLib, pixman, libjpeg, x264 and x265 development packages, and `uv`. On Debian/Ubuntu the package names are typically:

```sh
sudo apt install git build-essential pkg-config libglib2.0-dev libpixman-1-dev libjpeg-dev libx264-dev libx265-dev
```

Install `uv` from <https://docs.astral.sh/uv/> if your distribution does not package it, then run:

```sh
uv sync
uv run python tools/build.py --jobs 4
```

If configure reports a missing library, install the package that provides its `.pc` file and check `pkg-config --modversion glib-2.0 pixman-1` before retrying. On Linux, no Homebrew path is added; the system `pkg-config` search path is used.

## Build options

```sh
uv run python tools/build.py --help
```

| Option | Description |
| --- | --- |
| `--source PATH` | Use an existing official QEMU checkout instead of cloning into `.cache/source`. |
| `--build-dir PATH` | Build directory; defaults to `.cache/build`. |
| `--jobs N` | Parallel Ninja jobs, 1–64; default 4. Use `$(sysctl -n hw.ncpu)` on macOS or `nproc` on Linux. |
| `--with-cocoa` | Build the macOS Cocoa UI; the headless launcher does not need it. |

## How the build works

`qemu/source-manifest.json` enumerates the maintained source files and the original upstream hashes for overwritten files. `qemu/prepare_source.py` validates all destinations before writing any file. Repeating it is safe: files may match the official baseline, the previous installed version, or the desired version. Unrecognized edits are rejected so another worktree is not silently overwritten. The configure step targets `aarch64-softmmu`, enables TCG plugins, disables docs, and builds `qemu-system-aarch64` plus `qemu-img`. Normal launches load no observational plugins. The build never downloads Nikon firmware or user inputs.

## Troubleshooting

- **`meson not found in PATH; run 'uv sync' first`** — run the build through `uv run python tools/build.py`, not a system Python. `uv sync` must have completed.
- **QEMU configure rejects the Python version** — the build script must put `.venv/bin` (the uv CPython 3.12) first on `PATH`. Use `uv run python tools/build.py` rather than running `configure` directly with a system Python.
- **GLib/pixman/pkg-config not found on macOS** — confirm Homebrew is installed and `brew install pkgconf glib pixman jpeg-turbo x264 x265` succeeded; the script adds the Homebrew prefix returned by `brew --prefix`.
- **A source edit is rejected by `prepare_source.py`** — the destination has edits that are not the official baseline, the previous installed version, or this repository's version. Edit files in this repository, not in `.cache/source`.
- **Clean rebuild** — delete `.cache/build` and rerun `tools/build.py`. `.cache/source` can be kept; `prepare_source.py` revalidates it.
- **Runtime path errors** — keep the launcher `state_dir` short (Unix socket paths are limited to 104 bytes) and outside the repository. See [usage.zh-CN.md](usage.zh-CN.md) and [inputs.md](inputs.md).

## Source of truth

- `qemu/hw/`, `qemu/include/`, `qemu/target/`, `qemu/configs/`: editable C, header and build sources, including the shared EXPEED models.
- `zf_qemu/`: portable configuration, firmware hash checks, shared launch profile, FAT32 media tools and WebUI.
- `pyproject.toml`, `uv.lock`, `.python-version`: uv-managed CPython 3.12 environment with Pillow, Meson and Ninja.
- `tests/`: synthetic contracts; no firmware, captured pixels or dumps.
- `.cache/`: ignored upstream source and build output, recreated per worktree.

The installed QEMU source is build material. Edit this repository's maintained files and rerun the build. Use normal Git branches/worktrees from this repository's `main` for further work.

## Publication

Run the public tests and scanner, inspect `git diff --cached`, and archive the reviewed commit with `git archive`. Scan the extracted archive again before uploading. Do not commit local configuration, state directories, runtime manifests, photos, dumps, firmware, keys or research records. The repository's input fingerprint list contains only names, lengths and SHA256 values.
