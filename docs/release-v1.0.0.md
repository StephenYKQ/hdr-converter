# HDR Converter v1.0.0

English | [简体中文](#简体中文)

First release of HDR Converter, a desktop tool for grading PQ HDR still images and exporting Ultra HDR JPEG or single-frame HEVC Main10 MP4.

- Display P3-D65 PQ and BT.2020 PQ input selection.
- Lift, Gamma, Gain and Offset controls with numeric entry, wheel adjustment and independent reset.
- Multiple still-image decoders, batch processing, decode caching and optional resizing.
- JPEG quality / gain-map controls and HEVC quality / bitrate controls.
- English and Simplified Chinese README, with a new screenshot of the current interface.

This release provides **source code**. It does not include a standalone macOS or Windows app installer. See the README for setup and local macOS build instructions.

**Based on [OwenYou/hdr-tiff-to-uhdr-jpg](https://github.com/OwenYou/hdr-tiff-to-uhdr-jpg).** The original PQ TIFF → Ultra HDR JPEG pipeline and libultrahdr integration come from that project. HDR Converter adds the desktop grading workflow, broader image inputs, resizing and HEVC export. Upstream did not provide a root LICENSE file when checked; no blanket license is assigned to the upstream-derived code. Component licenses and modifications remain documented in `NOTICE.md`, `THIRD_PARTY_NOTICES.md`, `licenses/` and `libultrahdr/`.

Validation: 18 pipeline tests, 56 GUI checks, and the rebuilt macOS app runtime check passed on the local Apple Silicon macOS environment. The packaged runtime exported and verified both Ultra HDR JPEG and HEVC Main10 PQ outputs.

## 简体中文

HDR Converter 首个版本，用于调整 PQ HDR 静态图像并导出 Ultra HDR JPEG 或单帧 HEVC Main10 MP4。

- 支持 Display P3-D65 PQ 和 BT.2020 PQ 输入选择。
- 提供 Lift、Gamma、Gain 和 Offset 控制，支持数值输入、滚轮调整和分别重置。
- 支持多种静态图像格式、批量处理、解码缓存和可选的尺寸调整。
- 提供 JPEG 质量／增益图选项，以及 HEVC 质量／码率选项。
- 提供中英文 README 和当前界面的新截图。

本次发布提供**源码**，不包含 macOS 或 Windows 独立安装包。安装环境和本机构建方式请参考 README。

**基于 [OwenYou/hdr-tiff-to-uhdr-jpg](https://github.com/OwenYou/hdr-tiff-to-uhdr-jpg) 开发。** 原始 PQ TIFF → Ultra HDR JPEG 流程和 libultrahdr 集成来自该项目；HDR Converter 在此基础上增加桌面色彩调整流程、更多图像输入、尺寸调整与 HEVC 导出。检查时上游没有根目录 LICENSE 文件，本项目未对源自上游的代码统一指定许可证。各组件许可和修改说明见 `NOTICE.md`、`THIRD_PARTY_NOTICES.md`、`licenses/` 和 `libultrahdr/`。

验证：在本地 Apple Silicon macOS 环境通过 18 项流程测试、56 项界面检查及重新构建的 macOS 应用运行时检查；打包环境已成功导出并验证 Ultra HDR JPEG 和 HEVC Main10 PQ 文件。
