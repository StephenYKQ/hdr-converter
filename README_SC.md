# HDR Converter

一款用于调整 PQ HDR 静态图像并导出 Ultra HDR JPEG、Adaptive HDR HEIC、Apple Gain Map HEIC 或单帧 PQ HEVC MP4 的桌面工具。

[English](README.md) | 简体中文

![HDR Converter 界面](docs/GUI.png)

## ✨ 功能

- **四种输出选择**：Ultra HDR JPEG、Adaptive HDR HEIC、Apple Gain Map，或单帧 PQ HEVC MP4。
- **支持多种输入格式**：TIFF、PNG、JPEG、BMP、WebP、JPEG 2000、JPEG XL、TGA、QOI、Radiance HDR、OpenEXR、AVIF 和 GIF（仅读取第一帧）。
- **色彩调整**：Lift、Gamma、Gain 和 Offset，支持数值输入、滚轮微调、拖动控制和分别重置。
- **色彩空间选择**：Display P3-D65 PQ 或 BT.2020 PQ。传递函数固定为 PQ（ST 2084）。
- **调整输出尺寸**：输入像素数或百分比，并可锁定宽高比或分别指定宽高。
- **HEVC 设置**：默认匹配输入色彩空间，可选 BT.2020 或 P3-D65；编码配置可选 Main10、Main10 4:2:2，数据电平可选 Full 或 Video。
- **两种 Apple HEIC 格式**：macOS 15 及更新版本可选 Adaptive HDR 或旧版 Apple Gain Map。
- **批量处理**：拖放添加文件、复用已解码的图像数据、取消等待中的任务，并查看每个文件的导出日志。

界面采用紧凑布局，不提供图像预览。

## 📦 运行环境

- Python 3.12 或更新版本
- 使用 [uv](https://docs.astral.sh/uv/) 安装 Python 依赖
- 导出 HEVC 时需要支持 `libx265` 和 `zscale` 的 FFmpeg
- 导出 Ultra HDR JPEG 时需要兼容的 `libultrahdr` 运行库（仓库包含 macOS 和 Windows 的预编译运行库）
- 导出 Apple HEIC 需要 macOS 15 或更新版本；源码环境会在首次导出时使用 `swiftc` 编译 ImageIO/Core Image 写入器

## 🚀 快速开始

v1.1.0 提供源码下载，可按下方说明在本地构建 macOS App。

```bash
uv sync
uv run python gui.py
```

在 macOS 15 或更新版本中，可从命令行指定两种 Apple HEIC 格式：

```bash
uv run python convert.py input.tif output.heic --input-color-space p3 --output-format apple_gainmap
uv run python convert.py input.tif output.legacy.heic --input-color-space p3 --output-format apple_gainmap_legacy
```

在 macOS 上，`run_gui.command` 可从现有的 `.venv` 或 `.venv-mac` 环境启动界面。它不会创建环境或安装依赖。

macOS 应用包面向 Apple Silicon，使用以下命令构建：

```bash
.venv-mac/bin/pyinstaller --noconfirm HDRConverter.spec
```

打包前先运行 `scripts/build_apple_gainmap_writer.sh`（需要 Xcode Command Line Tools）。构建结果为 `dist/HDR Converter.app`。构建配置会从 `/opt/homebrew/bin/ffmpeg` 和 `/opt/homebrew/bin/ffprobe` 读取 FFmpeg，并将其打包进应用。重新分发应用前，请先确认 FFmpeg 的许可证及对应源代码提供要求。

## 🖼️ 图像处理

HDR Converter 读取源图像的像素值，不应用 ICC 变换，也不更改输入传递函数。程序会应用 Lift、Gamma、Gain 和 Offset 控制，将所选色彩空间映射到输出流程，再导出指定格式。当前流程仅接受 PQ（ST 2084）输入。

HEVC MP4 输出为单帧 PQ 视频，默认采用与输入相同的原色及 Full 数据电平；可选 BT.2020、P3-D65、Main10、Main10 4:2:2 和 Video 数据电平。编码器会写入 HDR10 mastering-display 与 content-light 元数据，并验证输出文件。

Ultra HDR JPEG 输出包含 SDR 基础图像和 HDR 增益图，并写入 ISO 21496-1 元数据及兼容旧查看器的 `hdrgm:` XMP。

Adaptive HDR HEIC 保留 Ultra HDR 的 SDR 基础图、RGB 增益图及 ISO 参数（macOS 15+／iOS 18+）。Apple Gain Map 是旧版格式，使用 Apple 旧式 MakerNote/XMP 元数据和单色增益图，保留 SDR 基础画面；因为增益图只有一个亮度通道且只能增亮，饱和高光颜色及比 SDR 更暗的 HDR 区域可能变化。HEIC 重新编码有损。实测结果和兼容性说明见 [HEIC 验证说明](docs/apple-gainmap-heic.md)。

实现细节见[色彩原色模型](docs/primaries-model.md)和[HEVC 导出选项](docs/hevc-export.md)。

## 📁 项目文件

```text
hdr-converter/
├── assets/                 # 应用图标源文件和 macOS 图标
├── docs/                   # 色彩模型、导出说明和界面截图
├── libultrahdr/            # 随项目提供的 Ultra HDR 编码器源码
├── licenses/               # 第三方许可证副本
├── scripts/                # 原生库与 Apple Gain Map 构建脚本
├── tests/                  # 流程和界面检查
├── tools/                  # 转换及诊断工具
├── gui.py                  # 桌面界面
├── processing.py           # 色彩调整与输出流程
├── exporter.py             # Ultra HDR JPEG 和 HEVC 导出
├── apple_gainmap.py        # Apple 兼容的 ISO Gain Map HEIC 导出
├── image_io.py             # 静态图像解码与缓存
├── HDRConverter.spec       # Apple Silicon macOS 应用构建配置
├── README.md
└── README_SC.md
```

大型本地测试图像、生成的导出文件、虚拟环境和构建产物已加入 `.gitignore`。

## 🔄 更新日志

### v1.1.0（2026-12-05）

- 增加 Adaptive HDR HEIC 和 Apple Gain Map HEIC 导出。
- HEVC 支持匹配输入或选择 BT.2020/P3-D65、Main10 4:2:2 及 Full/Video 数据电平。
- Resize 支持像素和百分比；锁定比例时仅输入一个控制尺寸。
- 默认显示全部设置，统一布局和 Gain Map 用词，GUI 使用 ST2084 标签并清空窗口标题。
- 改善按钮响应，减少格式和 Resize 切换时的布局跳动。

### v1.0.0（2026-12-03）

- 发布 HDR Converter 首个版本。
- 扩展上游 PQ TIFF 转 Ultra HDR JPEG 项目，加入桌面色彩调整和批量导出、更广泛的静态图像输入支持、尺寸调整以及 HEVC Main10 PQ 输出。
- 提供英文和简体中文说明文档。

## 📚 项目来源与致谢

HDR Converter 基于 [OwenYou/hdr-tiff-to-uhdr-jpg](https://github.com/OwenYou/hdr-tiff-to-uhdr-jpg)。该项目提供了最初的 PQ TIFF 转 Ultra HDR JPEG 流程及 `libultrahdr` 集成。本项目在此基础上增加了桌面界面、更多图像解码器、Lift/Gamma/Gain/Offset 色彩调整、尺寸调整、HEVC Main10 PQ 导出和上文所述的批量处理功能。HDR Converter 是独立项目，与上游作者没有隶属关系。

本次检查时，上游仓库没有 `LICENSE` 文件。注明来源本身并不代表获得了再分发许可。公开衍生源码前，请确认适用许可证或先取得上游作者许可。本仓库不会擅自为源自上游的代码添加许可证。

Resolve 风格的 Lift/Gamma/Gain/Offset 模型及 Offset 比例参考了 [DaVinci LGGO.dctl](https://github.com/thatcherfreeman/utility-dctls/blob/main/Utilities/DaVinci%20LGGO.dctl)，该代码采用 MIT License；具体说明及所需版权声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

`libultrahdr` 使用 Apache-2.0 许可证。请查看其随附许可证文件、[NOTICE.md](NOTICE.md) 及 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 中记录的源码修改和运行库说明。

ImageIO／Core Image 辅助图像导出方法参考 [chemharuka/toGainMapHDR](https://github.com/chemharuka/toGainMapHDR)，该项目采用 MIT License；许可证副本和来源说明见 `licenses/toGainMapHDR/` 与 `THIRD_PARTY_NOTICES.md`。

## 🤝 参与贡献

欢迎提出建议、反馈问题或贡献改进。提交问题时请提供操作系统、Python 版本、输入格式和相关导出日志。未经许可，请勿上传私人或受版权保护的测试图像。

## 👨‍💻 作者

**Stephen Yang Kaiqi 杨锴埼**

- 网站：[stecage.com](https://stecage.com)
- GitHub：[StephenYKQ](https://github.com/StephenYKQ)

AI 协助：v1.0.0 发布文档和项目更名，以及 v1.1.0 Apple Adaptive／Legacy Gain Map HEIC 功能由 OpenAI Codex 提供了协助。
