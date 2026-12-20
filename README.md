# Open Intelligence Lab · 个人智能研究与决策系统

v0.2.0 双语阅览室。基础功能使用 Python 3.11+ 标准库，离线翻译需下载额外依赖。数据保存在本机。

## Windows 快速开始

下载并解压仓库，在包含 research.py 的目录打开 PowerShell。首次体验运行

```powershell
py -3 research.py demo --open
```

浏览器将展示四条虚构样例。输入关键词或切换主题筛选。联网采集运行

```powershell
py -3 research.py collect --open
```

只查看历史数据运行 `py -3 research.py view --open`。Linux 将 py -3 换成 python3。
页面是静态快照，重新采集后刷新。若浏览器未启动，打开终端打印的 index.html。

## 数据与验证

- data/ 存放 library.db、index.html、report.md。demo-data/ 单独保存样例。页面和 Markdown 每次重新生成，请把个人笔记另存。关闭程序后可复制整个 data/ 留存。
- 配置了 OpenAI、Hugging Face、TechCrunch、MIT News、GitHub Blog 和 Crossref。主题按来源粗分，Crossref 查询标题相关的 20 条结果。仅手动采集，请遵守来源使用条款，避免频繁请求。
- 规范 URL 去除跟踪参数和片段，同一 URL 保留首次记录。相同摘要（缺失时用标题）只标记重复，保留不同链接。时间保留来源格式，采集时间采用 UTC。
- 查看页面顶部采集记录。新增为零可能是重复或空结果，失败会显示异常类型。全部失败时退出码非零。
- 运行 `py -3 -m unittest -v` 执行离线测试。六个来源尚未逐项实网验收。
- 当前只展示来源元数据和可用摘要，统一标记未验证。全文抽取、翻译、模型分析、多源核查、反馈和自动备份恢复留待后续版本。

## v0.2.0 从旧版升级

先备份 data 目录。将新版本的 research.py、reader.html、translate.cmd 放进旧目录，保留原 data。运行 `py -3 research.py view --open` 即可查看旧资料。点击列表在页内阅读，只有“打开原文”会跳转。

1. 可选补充缺失摘要。运行 `py -3 research.py enrich --limit 20 --open`，逐一读取来源域名下 HTTPS 页面的描述标签，跳过跨域链接和重定向。部分论文只有 DOI 和标题，仍可能无摘要。每次优先尝试未处理的记录。
2. Windows 双击 translate.cmd。首次会在用户环境安装 uv，再用独立 Python 3.12 环境安装 Argos Translate 并下载英译中模型。需要网络和磁盘空间，可能耗时较长。翻译在本机完成，每次最多处理 20 条，重复运行跳过已保存的译文。中断后可运行 view 重建页面。浏览器翻译仅为备用，效果取决于浏览器对本地文件的支持。
3. 摘录取来源片段开头约 620 字符，点展开可读完整片段。机器译文单独保存，供参考。未实现全文抓取、AI 归纳和事实核验。演示使用预置译文。
4. 连接异常自动重试一次，HTTP 状态错误不重试。采集记录显示异常详情。旧版错误需要重新采集才能获取详情。
