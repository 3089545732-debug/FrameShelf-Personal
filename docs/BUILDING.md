# 构建个人版

这是个人版源码。不要将自己的 `FrameShelf Personal` 数据目录、人物照片、项目参考或分析数据库放进安装包。模型仅使用公开的通用权重。构建和实机验证是不同步骤。

## 公共模型

安装基础 Python 依赖后，运行：

```sh
python packaging/bootstrap_models.py
```

它按固定 SHA-256 下载 BGE 搜索模型、Windows AST 声音模型与 Silero VAD。视觉模型由使用者在软件里主动选择、下载，不打入安装器。依赖来源、大小和哈希见 `packaging/dependency-manifest.json`。声音权重的 BSD-3-Clause 许可见 `licenses`。

## Windows x64 / ARM64

构建需要 Windows、Python 3.13、pip 和 NSIS 3.13。ARM64 与 x64 分别使用官方对应架构的 Python、PySide6、PyAV、NumPy、ONNX Runtime、OpenCV、FFmpeg 和 Ollama；不能通过改文件名转换架构。

1. 从 [Python 3.13.17 官方目录](https://www.python.org/ftp/python/3.13.17/) 取得对应 `embed` ZIP。
2. 从 [Ollama 0.40.16](https://github.com/ollama/ollama/releases/tag/v0.40.16) 取得 `ollama-windows-arm64.zip` 或 `ollama-windows-amd64.zip`，核对依赖清单中的 SHA-256。将官方程序、`lib` 和许可完整保留在一个干净目录中。
3. 从 [BtbN FFmpeg Builds](https://github.com/BtbN/FFmpeg-Builds) 取得目标架构的 FFmpeg / FFprobe，连同所需共享库及许可证放入同一运行时目录。版本见 `VALIDATION.md`；如更换版本，需重新验证并记录来源。
4. 准备公共模型后，示例：

```powershell
python packaging/build_windows.py --arch arm64 --python-zip python-3.13.17-embed-arm64.zip --runtime-dir C:\Vendor\arm64 --nsis C:\NSIS\makensis.exe --stage C:\Build\FrameShelfPersonal-arm64 --output C:\Build\FrameShelf-Personal-arm64-Setup.exe
```

x64 使用 `--arch x64`、amd64 Python ZIP 和 x64 运行时。较大的完整 GPU 运行库先由 LZMA ZIP 压缩，再用安装包内的 Python 展开，避开 NSIS 未压缩数据块大小限制，两个 CUDA 版本均保留。也可用 `--prepare-only` 仅准备目录，再在另一台构建机运行 `packaging/compile_installer.py`。脚本按对应 wheel 架构安装依赖，检查关键 PE 机器类型，创建稳定的个人版安装目录与开始菜单入口，卸载保留用户数据。NSIS 安装器启动程序为兼容引导，payload 才是目标架构。

发布前必须从安装包实际安装，在独立测试目录验证导入、视觉推理、自然语言检索、完整时长与跳转、声音、人物与口播组件、缓存清理及卸载。x64 在 ARM 的仿真通过不能替代物理 Intel / AMD 或独显验证。

## macOS Apple 芯片

需要 Xcode 命令行工具、macOS 26 SDK、Python 3.13、PyInstaller、FFmpeg / FFprobe，以及 `requirements-macos.txt` 依赖。`AppIcon.icns` 是本应用的图标。

将官方 Apple 芯片 Ollama 可执行文件及其配套库放入 `bin`，公共 BGE 模型放入 `native/search_model` 后，运行：

```sh
python3 -m pip install -r requirements-macos.txt pyinstaller
./build-mac.sh
```

入口使用原生 SwiftUI 前端和独立冻结后端。`native/package.py` 编译原生前端、Apple 声音分类组件和人物比对组件，再进行本地签名；正式 Developer ID 签名及 Apple 公证需要发布者自己的证书。

Mac 可选声音安装器位于 `packaging/mac-audio`。从其 `tools/uv-provenance.json` 的官方地址取得并验证 uv，解压 `uv` 到该目录；与应用一起打包时附上 uv 的 MIT / Apache 许可。安装器使用自身管理的 Python，按锁定依赖安装运行环境，再下载和验证固定版 Qwen2 Audio。不要复制开发机器的 Homebrew venv 或个人音频文件。

## 许可证与校验

保留 GPL、Qt 动态库替换条件及所有第三方许可。可从 `ATTRIBUTION.md` 中的官方来源取得第三方源码。Windows 与 Mac 各自记录最终包的 SHA-256，上传后重新核对 Release 资产大小和哈希。未做商业签名的包应在下载说明中明确写出。
