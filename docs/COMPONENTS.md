# 组件与模型

## 版本和来源

| 组件 | 用途 | 上游 |
| --- | --- | --- |
| PDFMathTranslate-next 2.9.0 | 共享通道与翻译接口 | [项目及许可](https://github.com/PDFMathTranslate/PDFMathTranslate-next) · AGPL-3.0 |
| BabelDOC 0.6.2 | 论文排版、字体与版面资源 | [项目及许可](https://github.com/funstory-ai/BabelDOC) · AGPL-3.0 |
| PyMuPDF 1.25.2 | PDF 读取和对照页输出 | [项目及许可](https://github.com/pymupdf/PyMuPDF) · AGPL-3.0 或上游提供的商业许可 |
| RapidOCR ONNX Runtime 1.4.4 | 本机图中文字识别 | [包说明](https://pypi.org/project/rapidocr-onnxruntime/) · Apache-2.0 |
| ONNX Runtime | 识别推理 | [项目及许可](https://github.com/microsoft/onnxruntime) · MIT |
| Google TranslateGemma 4B IT | 可选的本机英译中模型 | [原始模型](https://huggingface.co/google/translategemma-4b-it) · [Gemma 条款](https://ai.google.dev/gemma/terms) |
| llama.cpp b13630 | 可选的本机推理程序 | [Windows Vulkan x64 版本](https://github.com/ggml-org/llama.cpp/releases/tag/b13630) |

Python 依赖由安装器获取，版本见 [requirements-win-py312.txt](../requirements-win-py312.txt)。RapidOCR 另行安装，使用 BabelDOC 所需的无界面 OpenCV。为兼容 BabelDOC 的 BitStream 接口，保留 bitstring 4.4.0。其他依赖和模型按各自的上游条款使用。此清单不代替上游的许可文件。

## 在已有下载文件的电脑上安装模型

GitHub 包不内置模型、第三方可执行程序、虚拟环境或用户凭据。[模型说明](NOTICE.txt)和[随附条款副本](Gemma-Terms.txt)供查阅。下载前请核对官方现行条款。

1. 获取 [TranslateGemma 4B](https://ollama.com/library/translategemma:4b) 的指定 Ollama 模型层，SHA-256 见下表。已有 Ollama 安装时，可以在本地模型库的 blobs 目录中按完整摘要查找。
2. 获取 [llama.cpp b13630 的 Vulkan 压缩包](https://github.com/ggml-org/llama.cpp/releases/download/b13630/llama-b13630-bin-win-vulkan-x64.zip)。将两个路径换成自己的文件路径，运行以下命令。

```powershell
.\server\zotero-pdf2zh-next-venv\Scripts\python.exe -I -X utf8 .\tools\install_model.py --blob "C:\Downloads\original.gguf" --runtime "C:\Downloads\llama-b13630-bin-win-vulkan-x64.zip"
```

3. 阅读提示并确定是否接受使用条款。工具仅处理核验通过的固定版本。文本提取保留量化张量，移除视觉投影部分，补齐 Gemma 3 文本推理元数据。图中文字由独立的 RapidOCR 处理。

| 文件 | SHA-256 |
| --- | --- |
| 原始 Ollama 模型层 | `bdbf939b402e2f88fbe3e918beb777813009335756b4c17be7fe008dfe4815d4` |
| 提取后的文本模型 | `03e3faa24508d2df5345ebd88c3e7525dfd92762febc3217571de40d642c809c` |
| llama.cpp 运行时压缩包 | `f76d3e02b59c4eeff0f55f8256656ac8b34f092e690151903c4fac09637bf161` |

安装成功时，`PdfDesk/GoogleTranslateGemma/` 下应有 `translategemma-4b-q4_k_m.gguf` 和 `runtime/llama-server.exe`。自动安装会留下原始下载文件，确认本机翻译可用后可以自行备份原始下载文件。若上游文件变化，请先确认版本再更新提取脚本和校验值。

## 常见问题

- **共享服务不可用**。先等待重试。若仍无法工作，可在「通道」里选个人直连，或在准备好模型后使用本机翻译。
- **缺少排版资源**。联网运行 `server\zotero-pdf2zh-next-venv\Scripts\babeldoc.exe --warmup`。离线使用前先完成此步骤。
- **模型无法启动**。确认文件名、摘要和可用内存。检查 Windows x64 运行库与显卡驱动。Vulkan 加载失败时应用会尝试 CPU。若 Windows 缺少运行库，请参阅 [Microsoft Visual C++ 官方下载说明](https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist)。
- **找不到 Python**。安装完整的 x64 Python 3.12 和 Launcher，或在项目根目录运行 `.\tools\setup.ps1 -Python "C:\Python312\python.exe"`，替换为本机路径。
- **搬动安装目录**。Python 虚拟环境可能包含安装时的绝对路径。请在新目录重新解压并运行安装脚本，备份自己的术语表。
