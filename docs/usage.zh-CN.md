# 安装与本地运行

macOS（Apple Silicon）为本分支已验证的宿主；Linux 与 WSL 使用同一套 uv 环境与构建脚本。仓库仅发布源码、合成测试和输入摘要，不包含固件、dump、密钥、私人图片、运行日志或研究记录。

## 1. 环境要求

- Git 与 C/C++ 工具链（macOS 运行 `xcode-select --install`）
- [uv](https://docs.astral.sh/uv/)：按 `pyproject.toml`、`.python-version` 与 `uv.lock` 在 `.venv` 中准备 CPython 3.12、Pillow、Meson 和 Ninja
- 原生依赖：`pkg-config`、GLib、pixman、libjpeg、x264、x265 开发文件

QEMU configure 需要 Python 3.12 或更高版本；`tools/build.py` 会把 `.venv/bin`（以及 macOS 的 Homebrew 前缀）放到 `PATH` 与 `PKG_CONFIG_PATH` 前面，因此不需要系统 Python、pip 或单独安装 Meson/Ninja。详细说明见 [build.md](build.md)。

## 2. 安装与构建

### macOS（Apple Silicon）

```sh
xcode-select --install
brew install uv pkgconf glib pixman jpeg-turbo x264 x265
git clone https://github.com/zhaoyi48/zf-qemu.git
cd zf-qemu
uv sync
uv run python tools/build.py --jobs "$(sysctl -n hw.ncpu)"
```

构建脚本会：

- 将官方 QEMU 11.2.0 源码浅克隆到 `.cache/source`（只下载官方源码，不下载固件）
- 按 `qemu/source-manifest.json` 校验并安装本仓库维护的模型源码
- 在 `.cache/build` 生成 `qemu-system-aarch64` 与 `qemu-img`

启动器始终使用 `-display none` 无窗口运行，因此 macOS 默认不构建 Cocoa 界面；需要 QEMU 原生窗口时给构建脚本加 `--with-cocoa`。

### Linux / WSL

安装等价的依赖与 `uv`。Debian/Ubuntu 参考包名：

```sh
sudo apt install git build-essential pkg-config libglib2.0-dev libpixman-1-dev libjpeg-dev libx264-dev libx265-dev
```

随后执行：

```sh
uv sync
uv run python tools/build.py --jobs 4
```

若 configure 报缺少某个库，按提示安装对应的开发包，并先用 `pkg-config --modversion glib-2.0 pixman-1` 检查搜索路径。

### 常用构建参数

| 参数 | 说明 |
| --- | --- |
| `--source PATH` | 使用已有的官方 QEMU 源码目录，跳过自动克隆 |
| `--build-dir PATH` | 构建目录，默认 `.cache/build` |
| `--jobs N` | 并行任务数（1–64），默认 4 |
| `--with-cocoa` | 在 macOS 上同时构建 Cocoa 界面 |

离线重建可删除 `.cache/build` 后重跑 `tools/build.py`；`.cache/source` 会被 `prepare_source.py` 重新校验。不要直接修改 `.cache/source`，应修改仓库中的 `qemu/` 源码后重新构建。

## 3. 准备本地输入与配置

将 `config.example.json` 复制到仓库外的本地私有位置，按需填写路径。`qemu` 通常指向 `.cache/build/qemu-system-aarch64` 的绝对路径；相对路径基于配置文件所在目录解析。

```json
{
  "qemu": "/path/to/zf-qemu/.cache/build/qemu-system-aarch64",
  "inputs": {
    "eg": "/path/to/private-inputs/eg.bin",
    "loader": "/path/to/private-inputs/loader.bin",
    "snor_user": "/path/to/private-inputs/snor-user.bin",
    "li": "/path/to/private-inputs/li.bin",
    "mcu": "/path/to/private-inputs/mcu.bin"
  },
  "state_dir": "/path/to/state",
  "firmware_check": "strict"
}
```

- `eg`、`loader`、`li`、`mcu` 为固定固件组件，启动前校验长度与 SHA256；默认 `firmware_check: "strict"`，任一不匹配即停止。设为 `"warn"` 时仅报告差异并写入运行 manifest，长度与缺失检查仍然生效。指纹见 [inputs.md](inputs.md) 与 `zf_qemu/inputs.json`。
- `snor_user` 必填：填自己的 Zf 导出的 SNOR_USER 用户区原始镜像，而不是 EG、整包固件或未处理的整片 Flash dump。
- `nand` 可选：填兼容模型的模拟 NAND 镜像模板，而不是 LI 组件文件；没有模板时省略该键，不要填空字符串。默认 profile 在缺少 NAND 模板时使用模型默认 NAND 初始化，并在 RTOS 发布 MASTER 后重新装载传入的 LI（`li-restage=on`）。
- `state_dir` 用于 Unix socket、卡片、日志和运行目录，路径应尽量短（Linux 与 macOS 的 Unix socket 路径上限均为 104 字节）；macOS 未配置时默认使用 `~/Library/Caches/zf-qemu`。同一个 `state_dir` 不能同时被两个运行中的 VM 使用。
- 可选 `media` 对象可指定 `sd` / `microsd` 的本地原始 FAT32 模板；未提供时自动生成空白模拟卡，运行写入使用每轮独立的 qcow2 覆盖层。

校验配置与输入：

```sh
uv run python -m zf_qemu verify --config /path/to/local-config.json
```

两个本地镜像（`snor_user`、可选的 `nand`）只检查存在且可读，不绑定大小或 SHA256；可读并不保证与模型格式/几何兼容，也不保证一定能启动成功。

## 4. 命令行运行

```sh
# 无限时长，Ctrl+C 停止
uv run python -m zf_qemu run --config /path/to/local-config.json

# 限定运行秒数
uv run python -m zf_qemu run --config /path/to/local-config.json --seconds 120

# 覆盖 QEMU 可执行文件路径
uv run python -m zf_qemu run --config /path/to/local-config.json --qemu /path/to/qemu-system-aarch64
```

命令行与网页共用同一份输入校验和 VM profile，均明确加载 LI，默认没有会话时限。默认 profile 已启用 `li-wait-ipc=on`（等待 RTOS 在共享内存发布 MASTER 后再启动 Linux）与 `li-restage=on`（缺少 NAND 模板时，在 MASTER 交接时重新装载 LI），无需额外手写 `--option`。当前默认配置已验证可启动到 Linux BusyBox shell，并输出 LCD 首帧与实时扫描画面。

`--option KEY=VALUE` 可在命令行覆盖机器参数，例如镜头默认参数：

```sh
uv run python -m zf_qemu run --config /path/to/local-config.json --option zf-lens-settings=137:560
```

表示 137 mm、f/5.6（冒号后的整数是光圈值 × 100）。命令行使用显式参数或默认 50 mm、f/1，不读取网页保存的镜头设置。运行时也可通过 QMP 的 `qom-set` 写入 `/machine` 的 `zf-lens-settings` 属性，并通过 `zf-lens-state` 查看编码和参数回复计数。

## 5. 网页控制台运行

```sh
uv run python -m zf_qemu web --config /path/to/local-config.json --port 8766
```

打开 `http://127.0.0.1:8766/` 后点击“启动”。服务只监听回环地址。

### 画面与接口

- 抓帧循环按 30 FPS 目标运行，受 QEMU 30 Hz 扫描节拍与宿主负载限制；启动/动态画面实测约 25–30 FPS。
- 只有面板帧计数、尺寸或 blank 状态变化时才重新抓帧并编码 PNG；静态画面不重复写快照，blank 面板不写 PPM。
- `/api/state` 返回小体积 JSON（设备状态与 `frame.lcd` / `frame.evf` 的版本和 blank 标记）；PNG 通过 `/api/frame/lcd.png?v=N` 与 `/api/frame/evf.png?v=N` 按版本加载。
- 图像字段不再以 base64 放进 `/api/state`；外部脚本若依赖旧的 `lcd` / `evf` / `native_lcd` / `native_evf` 字段，请改用 `frame` 元数据与上述帧接口。

### 控件与模拟输入

- 支持后屏 LCD、EVF、顶部段码状态屏、原生按键/导航/快门/模式杆/Fn 按住与锁定、前后拨盘、复古拨盘输入、LED 状态、镜头模拟参数、SD/microSD 上传和自定义传感器测试图片；未完成的模型功能会禁用或标注。
- 快门滑杆与转盘均从 `1/3 STEP` 开始，顺时针依次为 `1/8000 s` 至 `4 s`，最后是 `B`、`T`、`X`，20 个位置等角度分布。界面标签和后端共用一份顺序表；原始接点码保持，标签与实机触点的完整对应仍待验证。
- 上传文件到模拟卡前需先停止 VM。修改传感器输入会重启正在运行的 VM，因为图像源在启动时加载。
- EVF 接近感应选择器下方可设置模拟镜头的光圈和焦距。光圈提供 f/1、1.2、1.4、1.6、1.8、2、2.2、2.5、2.8、3.2、3.5、4、5、5.6、6.3、7.1、8、9、10、11、13、14、16；焦距支持 6–1200 mm 的任意整数。设置保存在本地 `state_dir/lens-settings.json`，刷新页面和重启会话后仍保持；停止期间也可设置。
- 这两个控件改变合成镜头的原生串行参数回复，由机内程序读取。当前光圈实现为报告相同最小/最大光圈的固定光圈镜头，不模拟光圈马达或光学景深；焦距按镜头协议的对数码量化，设备状态中同时列出请求值和近似编码值。不会把用户参数直接绘入 OSD。镜头协议仍是实验模型，不代表完整实机镜头兼容性。

## 6. 本分支启动与显示修复摘要

- 非 service-core 的 CPU 执行 `WFE` 时改为让出（yield），不再进入等待 `SEV` 的休眠；避免多核启动阶段 CPU1/CPU2 睡死后 CPU0 卡在多核同步槽位。
- 移除启动后把 PC5（电源开关关机位）拉高 3 秒再拉低的序列，直接保持 `C5=0`（开机），避免 RTOS 读到关机状态后执行待机下电。
- 待机计时器自动息屏后，EXPEED 从未映射的 ROM 服务页执行待机下电，模型将其识别为待机（`zf-power-state=standby`）而不是关闭 QEMU；待机下电期间 MCU 继续运行，WebUI 状态显示“待机”。任意按键、快门或旋钮会触发唤醒：EXPEED 置 resume（port 3 bit 6 高）并从镜像入口重新启动，恢复画面；MCU 下电后的按键保护窗口内（约 5 秒）的按键会延迟到窗口结束后重放，不会丢失。
- 默认 profile 使用 `li-wait-ipc=on` 等待 RTOS 发布 MASTER，确保 LaMainApp IPC 初始化完成；缺少 NAND 模板时由 `li-restage=on` 在交接时重新装载 LI。
- CPU3 释放后在 `arm_emulate_firmware_reset` 之后重建 hflags，符合 QEMU 11.2 的契约。
- WebUI 抓帧改为按需快照、持久 QMP 连接、独立帧端点与更短的前端轮询，画面刷新从原 3 FPS 上限提升到最高 30 FPS。

## 7. 验证与测试

```sh
uv run python -m unittest discover -s tests -p 'test_*.py'
uv run python tests/check_release_tree.py .
```

构建回归可使用 `uv run python tests/run_contracts.py`。测试只使用合成数据，通过测试不等于实机行为或画质等价。验证范围与限制见 [verification-status.md](verification-status.md)。

## 8. 常见问题

- **`meson not found in PATH; run 'uv sync' first`**：先执行 `uv sync`，并通过 `uv run python tools/build.py` 构建。
- **configure 报 Python 版本过低**：构建脚本需把 `.venv/bin` 放到 `PATH` 前面；不要用系统 Python 直接运行 `configure`。
- **macOS 找不到 glib/pixman/pkg-config**：确认 Homebrew 已安装且 `brew install pkgconf glib pixman jpeg-turbo x264 x265` 成功；脚本使用 `brew --prefix` 设置路径。
- **提示固件 SHA256 不匹配**：默认 strict 会拒绝启动。使用匹配的固件组件，或在了解风险后设置 `"firmware_check": "warn"`（长度与缺失检查仍生效）。
- **提示 `A VM is already using this state_dir`**：同一 `state_dir` 已有运行中的会话。先停止旧会话/残留 QEMU 进程，或为配置换一个 `state_dir`。
- **网页黑屏**：先查看 `/api/state` 中的 `frame.lcd.blank` 与 `state['zf-panel-state']`；面板处于 blank（输出未启用）时页面按设计显示黑屏而不保留旧帧。
- **Unix socket 路径过长**：缩短 `state_dir` 路径；Linux 与 macOS 的 socket 路径上限均为 104 字节。

## 9. 已知限制

模拟器仍不完整。合成电池、镜头与传感器只提供功能模型；视频录制、全部 Linux 服务、光学表现与实机等价性不作为发布承诺。详见 [verification-status.md](verification-status.md)。
