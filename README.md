# 译页 · Yiye

**拖入英文 PDF，读简体中文。** 译页是一款 Windows 桌面应用，适合批量阅读英文论文、课程讲义和从 PPT 导出的 PDF。当前版本支持英语 → 简体中文。

![译页宣传封面](assets/cover-landscape.png)

[横版演示 · 44 秒](assets/Yiye-landscape.mp4) · [竖版演示 · 44 秒](assets/Yiye-portrait.mp4) · [使用说明](PdfDesk/使用说明.txt) · [依赖和模型](docs/COMPONENTS.md)

## 用鼠标就能完成的事

- **一份直接翻译**。把一份 PDF 拖到桌面快捷方式，松开鼠标就开始。
- **一批按顺序翻译**。将多份文件一起拖入，确认列表后点击「开始翻译」。每份都有自己的进度和「移除」键。
- **随时调整**。移除当前文件，下一份继续。移除排队中的文件，就跳过它。点底部「停止翻译」会停止整批。移除记录会保留原件和已保存的译文。
- **打开译文**。已完成的文件可单独查看。默认保存到原件旁的 `PDF译文` 文件夹，同名文件自动编号。移除最后一条记录会回到首页。

![示例任务队列，显示完成、正在翻译和排队中的文件](assets/queue.png)

## 安装

1. 使用 Windows 10 / 11 x64 和 .NET Framework 4.8。安装 [Python 3.12 x64](https://www.python.org/downloads/windows/)，保留 Python Launcher 和 pip。安装前可在终端运行 `py -3.12 --version` 确认。
2. 下载并完整解压项目到一个可写的短路径，例如 `C:\Yiye`。请单独安装，不要覆盖已有的 Zotero 或 PDF2ZH 目录。第一次安装需要联网。
3. 双击根目录的 `setup.cmd`。脚本建立独立虚拟环境，安装依赖，检查 OCR，预备 BabelDOC 资源，编译桌面程序并创建快捷方式。已有同名快捷方式会保留。首次下载可能较慢。
4. 打开 `PdfDesk\PdfDesk.exe` 或新建的桌面快捷方式。只用在线翻译时，到这里就可以开始。离线翻译还需安装下方的本地模型。

安装脚本不会读取旧版的 API Key。无需安装 Zotero，也无需配置原来的 D 盘目录。若脚本被系统阻止，请先核对脚本来源和内容，在可信的本地检出目录中运行。不要关闭系统安全防护。

## 选择翻译方式

| 通道 | 需要什么 | 注意事项 |
| --- | --- | --- |
| PDF2ZH 共享 | 网络，无需个人密钥 | 共享免费额度，高峰容易限流。连续失败时可换通道。 |
| 硅基流动个人直连 | 网络和[个人 API Key](https://cloud.siliconflow.cn/account/ak) | 固定使用 [Qwen2.5-7B-Instruct](https://www.siliconflow.cn/models/Qwen%2FQwen2.5-7B-Instruct)。制作演示时该模型标为免费，价格、资格和速率以平台最新说明为准。 |
| Google TranslateGemma 4B | 提前下载本地模型和排版资源 | 安装完成后可断网翻译，无需 API Key。先尝试显卡，加载失败时尝试 CPU。 |

**在线模式**会把提取的文字及匹配的术语发往所选服务。遇到限流会等待重试，程序不会擅自更换通道。密钥在应用里填写，可选择仅本次使用，或通过 Windows 当前账户加密保存。不要将个人配置、API Key、稿件或运行日志提交到仓库。

### 启用离线模式

先完成 `setup.cmd`，然后运行 `install-offline.cmd`。阅读 [Gemma 使用条款](https://ai.google.dev/gemma/terms)，确认接受后按提示输入 `YES`。安装器从 [Ollama](https://ollama.com/library/translategemma:4b) 下载指定模型层，从 [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13630) 下载运行时，校验文件并提取文本模型。无需安装 Ollama。之后打开「仅本机翻译」。

原始模型约 3.30 GB，提取的文本模型约 2.49 GB。建议为模型准备至少 7 GB 可用空间，另为 Python 依赖和译文留出空间。源文件校验失败时请勿跳过校验。已有对应模型文件时可参照[手动安装说明](docs/COMPONENTS.md)。

## 论文、课件与图中文字

| 模式 | 适用场景 | 结果 |
| --- | --- | --- |
| 智能选择 | 混合拖入文献和讲义 | 根据页面方向和文字量选择排版 |
| 论文原版式 | 有文本层的学术 PDF | 优先输出中文和双语两版。原版式处理失败时可回退到逐页对照。 |
| 课件对照 | 幻灯片、扫描页或复杂图表 | 左边保留原页，右边显示中文，空间不足时续页 |

打开「识别图片文字」后，RapidOCR 在本机识别英文标签。论文的图中文字另存为对照文件，课件的标签放在译文旁边。程序保留原图。手写、低清和旋转文字可能漏识别，公式、术语和数字请对照原文核查。

![使用本地模型翻译合成课件的实测结果](assets/comparison.png)

安装时，程序会从 `PdfDesk/glossary.example.tsv` 创建本机词表，已有词表会保留。点击「编辑术语表」打开 `PdfDesk/术语表.tsv`，每行填写一个英文词组和对应中文，用 Tab 键分隔。请只修改本机词表，自行备份，不要公开上传。

分享项目时请使用干净的源码副本。在本机运行后，安装目录可能含有个人词表、偏好设置和译文。请勿把使用过的目录直接拖到网页上传。

## 开发和验证

桌面端是 WPF，翻译端是 Python。窗口通过标准输入向工作进程传递密钥，工作进程通过标准输出报告进度。模型、OCR、Python 依赖和个人设置均在安装或运行时生成。

在项目根目录打开 PowerShell，安装后可运行以下命令。

```powershell
.\build.ps1
.\server\zotero-pdf2zh-next-venv\Scripts\python.exe -I -B -X utf8 .\tests\smoke.py
.\server\zotero-pdf2zh-next-venv\Scripts\python.exe -I -B -X utf8 .\tests\test_channels.py
.\tests\queue.ps1
```

通道测试模拟网络响应，不使用真实账号。队列测试在临时目录中用模拟任务验证移除、等待重试、停止、完成和重置。宣传片使用实际应用界面和模拟队列，演示进度经过压缩，不代表翻译耗时。课件画面取自本地模型翻译的自制示例。

第三方依赖、模型条款和版本见 [COMPONENTS.md](docs/COMPONENTS.md)。
