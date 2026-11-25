# FrameShelf 个人版

用一句话，找回照片和视频里想要的那个画面。

我平时剪视频时，最费时间的往往不是剪，而是找素材：记得拍过一台银色电脑，记得某段视频里有鸟叫，却想不起文件名。于是做了 FrameShelf 个人版，把预览、整理、画面分析和自然语言搜索放在一个本地素材库里。

直接添加照片、视频或文件夹就能开始使用。不需要注册账号，也不用先填写一整份脚本。AI 是可选的，模型和素材索引放在自己的电脑上。

## 实际界面

下面是 Windows ARM64 版真实运行时的程序窗口。为了不公开私人素材，截图使用我生成的演示图片和测试视频；描述与声音结果来自实际运行。

<img src="docs/images/library.png" width="1120" alt="FrameShelf 个人版素材库，左边选择素材集，右边查看简短画面描述">

<table>
  <tr>
    <td width="50%"><img src="docs/images/local-ai.png" alt="本地 AI 页面：模型选择、分析精度和个人参考"><br><sub>模型和精度自己选，下载前能看到大小与内存建议</sub></td>
    <td width="50%"><img src="docs/images/audio.png" alt="声音分析与完整视频预览"><br><sub>声音按需分析，结果保留时间，点一下回到相应片段</sub></td>
  </tr>
</table>

## 先说适用范围

这次提供三个安装包，应用名称统一为 **FrameShelf 个人版**。

| 你的电脑 | 选择的安装包 | 本次验证 |
|---|---|---|
| Apple 芯片 Mac | macOS arm64 ZIP | macOS 27.2.1；应用最低要求 macOS 26 |
| Intel / AMD Windows 电脑 | Windows x64 安装器 | 在 Windows 11 ARM 虚拟机中通过 x64 仿真验证；还没有物理 Intel / AMD 电脑和独显实测 |
| Snapdragon 等 Windows ARM 电脑 | Windows arm64 安装器 | Windows 11 ARM 虚拟机，Python、Qt、FFmpeg、本地推理和声音组件均核对 ARM64 架构 |

不提供 32 位 Windows 或 Intel Mac 安装包。Windows 安装器本身使用 NSIS 的兼容启动程序，安装后的 ARM64 应用与主要依赖是 ARM64。

AI 分析的速度取决于模型、CPU、显存、内存和视频长度。建议先从推荐的小模型试起，再选择更大的模型；容量建议不等于每台电脑的实测最低要求。

## 快速上手：第一次安装

> 打开 [Releases 下载页](https://github.com/Tsing-Z-QZ/FrameShelf-Personal/releases)，选择对应系统的安装包。GitHub 自动附带的 **Source code** 是源码，不能直接双击当软件用。

### 步骤零：确认电脑架构

- Mac： → 关于本机，芯片应为 M 系列。
- Windows：设置 → 系统 → 系统信息，查看“系统类型”。Intel / AMD 选 x64，ARM 处理器选 arm64。

### 步骤一：安装应用

**Mac**

1. 下载并解压 `FrameShelf-Personal-v0.39.1-macOS-arm64.zip`。
2. 把 `FrameShelf 个人版.app` 拖进“应用程序”。更新时先退出旧版，再替换。
3. 第一次打开如果提示无法验证开发者，先确认来自本仓库的 Release，再按 [苹果的说明](https://support.apple.com/zh-cn/102445) 在“系统设置 → 隐私与安全性”中处理。当前包为本地签名，尚未做 Apple 公证。

**Windows**

1. 运行对应的 `FrameShelf-Personal-v0.39.1-Windows-…-Setup.exe`。
2. 按提示安装，在开始菜单打开“FrameShelf 个人版”。默认安装在当前用户的程序目录，不需要替换公司的 FrameShelf。
3. 当前安装器未使用商业代码签名证书。若系统提示未知发布者，请核对下载来源和随 Release 提供的 SHA-256。

### 步骤二：添加自己的素材

点击右上角添加按钮，选择照片、视频或文件夹，也可以直接拖进窗口。软件建立索引和预览，保留原文件。

需要区分几款电脑、手机或其他物品时，选中素材 → **补充说明**，把每个物品的名称、颜色、外观线索和对应照片分别填写。几组照片分别对应几个物品，不会把所有型号强行写进每条描述。补充说明可以留空，长脚本在文件信息中折叠显示。

### 步骤三：选模型，再分析

1. 打开 **本地 AI**，查看模型大小与内存建议。
2. 下载合适的视觉模型，完成后选择使用；不会自动替你下载大模型。
3. 回到素材库，选择要分析的素材，点击 **分析**。可以暂停和继续，已有结果保留。
4. 快速整理默认每 3 秒一帧，细致查找可选每 1 秒一帧。后台保留时间数据，前台显示几句话概述。

稳定的长口播会先通过多个位置的“明显人脸 + 持续语音 + 构图稳定”判断，自动用少量画面概览，减少重复运算。它不依赖某一个人的参考照，也不以选了哪款视觉模型作为判断条件。不是所有长视频都会被当成口播；需要看细节时可对单个素材选择 **口播也逐秒**。

### 步骤四：需要声音时再勾选

勾选 **分析声音**，再开始分析。软件读取完整音轨，并用重叠片段覆盖中间和结尾，不是每条视频只听开头十秒。模型仍可能漏掉短促、微弱或混在噪音中的声音；“覆盖完整”不代表“百分之百识别”。

- **Windows**：安装包内置约 91 MB 的 AST 声音分类模型，适合鸟叫、音乐、说话、环境声等类别。它不转写台词，也不保证识别任意一种声音。弱鸟叫会保留为“疑似鸟叫”。
- **Mac**：使用可选的 Qwen2 Audio 声音理解组件，并结合 Apple 的声音分类结果约束描述。第一次使用声音前，打开 ZIP 中的 **声音组件（可选）** 文件夹，双击 **安装可选声音组件.command**。需联网下载约 6.6 GB 模型和运行组件，建议预留 14 GB 空间，安装后重开应用。不勾选声音时不需要这一步。

两个平台的声音方案不同，暂不把它们的效果或速度当作完全一致。声音分析只在勾选后执行，参考图、照片、原视频和音轨不会发到云端推理服务。

## 我平时会用到的功能

- **预览和扫看**：悬停快速看视频，选中后播放完整素材。
- **用意思找画面**：例如“放在木桌上的银色笔记本电脑”“两台电脑一起出现的镜头”。搜索已有画面和声音索引，支持近似意思，并保留命中时间。
- **多物品参考**：每款物品单独配图，也能记录同一款有几台、不同型号是否同框。只在画面有依据时引用名称。
- **人物参考**：可以主动添加人物姓名与照片，供本机比对；名字不会从脚本中的一段话直接推断出来。
- **声音时间点**：按声音结果跳转，播放原片再判断是否合用。
- **任务看得见**：分析、暂停和完成状态及时更新，底部显示预计总用时与剩余时间。估计值会随实际速度调整。
- **数据自己管**：查看各素材集的分析数据占用，调整预览缓存上限，分别清理预览和分析。

## 数据保存在哪里

| 系统 | 素材库、设置与模型 |
|---|---|
| Mac | `~/Library/Application Support/FrameShelf Personal` |
| Windows | `%LOCALAPPDATA%\FrameShelf Personal` |

预览、缩略图、描述和索引是软件生成的数据。清理预览缓存保留 AI 结果，下次预览会重新生成；删除某个素材集的**分析数据**，则需要重新分析才能按画面或声音内容搜索。移出素材库不会删除原照片和视频。卸载应用也保留这份用户数据，彻底移除时可自己再删除对应文件夹。

个人版使用独立的数据目录和本地服务端口，与公司版分开；安装包没有公司账号设置，也不带作者的已有素材库。

有问题可在 [Issues](https://github.com/Tsing-Z-QZ/FrameShelf-Personal/issues) 留下系统版本、处理器架构、模型和操作步骤。发截图或日志前请去掉自己的路径、照片和私人内容。

## 想看看代码

源代码、构建入口和验证范围一起放在仓库中。详见 [构建说明](docs/BUILDING.md)、[验证记录](VALIDATION.md) 和 [开源与版权说明](ATTRIBUTION.md)。应用代码采用 [GPL-3.0-or-later](LICENSE)，模型与第三方组件保留各自许可。

---

## English

FrameShelf Personal is a local photo and video library. I built it to find remembered shots without having to remember file names. Add files or folders, preview them, optionally analyze their pictures and sounds, and search using a description such as “a silver laptop on a wooden desk.” Saved moments retain their timestamps.

Download the matching installer from [Releases](https://github.com/Tsing-Z-QZ/FrameShelf-Personal/releases). The automatically generated Source code archives are not installers. Apple silicon Macs require macOS 26 or later; Windows packages target x64 or ARM64, not 32-bit Windows.

The Mac app has been tested on macOS 27.2.1. Both Windows architectures have been exercised inside Windows 11 ARM: ARM64 runs natively, while x64 runs under emulation. Physical Intel/AMD computers, discrete GPUs, and every supported media format have not been tested.

First add your media, open Local AI, download and select a model, then analyze selected items. Product names, individual reference pictures and notes are optional. Multi-point face and speech checks can shorten stable talking-head analysis, with a per-file override for a full timeline.

Sound analysis is opt-in and covers the complete soundtrack with overlapping windows, including the tail. Windows includes a roughly 91 MB AST AudioSet classifier; it identifies sound categories rather than transcribing speech. Mac uses optional Qwen2 Audio and Apple sound classification: run the optional sound component installer included in the Mac ZIP before enabling it. This downloads about 6.6 GB of model weights plus its runtime. Coverage does not guarantee that every brief or faint sound will be recognized. The implementations and results differ between platforms.

Original media and reference photographs stay on your machine. Model setup needs a network connection; inference is local. User data is stored under `FrameShelf Personal` in Application Support on Mac or LocalAppData on Windows. Preview cache can be cleared without losing analysis. Deleting analysis requires reanalysis; removing an item or uninstalling the application retains the original media.

The current packages are not commercially signed or Apple-notarized. Check their release origin and SHA-256. See [validation](VALIDATION.md), [building](docs/BUILDING.md), [license](LICENSE), and [third-party credits](ATTRIBUTION.md).
