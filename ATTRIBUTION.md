# 开源与版权说明

FrameShelf 个人版的应用代码采用 GPL-3.0-or-later。独立模型与第三方组件保留原有许可；它们不因打包而改变许可。安装包不包含作者的素材库、人物照片或分析记录。

| 组件 | 来源与许可 |
|---|---|
| Python 3.13.17 | [CPython](https://www.python.org/downloads/release/python-31317/)，PSF，安装目录保留 LICENSE.txt |
| PySide6 / Qt 6.12 | [Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/)，LGPL-3.0 / GPL-3.0，保留 wheel 内许可与动态链接库。可替换相容的动态库后重新运行 |
| NumPy / Pillow / PyAV | [NumPy](https://numpy.org/)、[Pillow](https://python-pillow.org/)、[PyAV](https://pyav.org/)，分别 BSD、HPND / MIT-CMU、BSD-3-Clause，保留各发行包许可 |
| ONNX Runtime | [Microsoft](https://github.com/microsoft/onnxruntime)，MIT，保留原 wheel 许可 |
| OpenCV / YuNet / SFace | [OpenCV](https://github.com/opencv/opencv) / [OpenCV Zoo](https://github.com/opencv/opencv_zoo)，代码 Apache-2.0；YuNet MIT，SFace Apache-2.0；模型许可见 face_models |
| Silero VAD | [snakers4/silero-vad](https://github.com/snakers4/silero-vad)，MIT，Windows ARM64 语音活动检测 |
| AST / AudioSet ONNX | [MIT AST](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593)，BSD-3-Clause；[ONNX 转换](https://huggingface.co/onnx-community/ast-finetuned-audioset-10-10-0.4593-ONNX)，固定版本及哈希见 packaging/dependency-manifest.json |
| Ollama 0.40.16 / llama.cpp | [Ollama](https://github.com/ollama/ollama/tree/v0.40.16) / [llama.cpp](https://github.com/ggml-org/llama.cpp)，MIT；显卡运行库保留供应商许可 |
| FFmpeg | [FFmpeg](https://ffmpeg.org/) / [BtbN 构建](https://github.com/BtbN/FFmpeg-Builds)，Windows x64 为 GPL 构建，ARM64 为 LGPL 共享库构建；每个包保留构建所附许可和配置，源版本见 VALIDATION.md |
| BGE-small-zh-v1.5 | [BAAI](https://huggingface.co/BAAI/bge-small-zh-v1.5)，MIT；[Ollama GGUF](https://ollama.com/quentinz/bge-small-zh-v1.5)，用于本地中文语义索引 |
| Qwen 视觉 / 音频模型 | [Qwen](https://huggingface.co/Qwen) / [MLX 转换](https://huggingface.co/mlx-community/Qwen2-Audio-7B-Instruct-4bit)，依各模型原许可，下载前可查看模型来源；声音模型 Apache-2.0，选装，不随 Mac 主应用打包 |
| MLX / mlx-audio / Transformers | [MLX](https://github.com/ml-explore/mlx)、[mlx-audio](https://github.com/Blaizzy/mlx-audio)、[Transformers](https://github.com/huggingface/transformers)，MIT / Apache-2.0，Mac 可选运行组件 |
| uv | [astral-sh/uv](https://github.com/astral-sh/uv/tree/0.13.10)，MIT / Apache-2.0，仅用于可选声音组件的安装 |
| NSIS | [NSIS](https://nsis.sourceforge.io/License)，zlib/libpng 等，用于 Windows 安装器 |

声音分类的中文名称由应用整理。模型的分数是分类置信参考，不是客观正确率。模型不能覆盖世界上所有声音，弱声音可能漏检；用户可播放对应位置自行判断。

第三方源码可从以上官方地址取得。修改和重打包方法见 [构建说明](docs/BUILDING.md)；发布标签中的应用源码与对应安装包同时提供。
