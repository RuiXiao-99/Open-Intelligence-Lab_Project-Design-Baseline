# Open Intelligence Lab · 个人智能研究与决策系统

v0.1.0 本地研究收件箱。Python 3.11+，仅用标准库，无需密钥。数据保存在本机。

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
