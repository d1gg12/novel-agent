# novel-agent

简体中文 · [English](README.md)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

`novel-agent` 是一款隐私优先、完全本地运行的 EPUB 终端阅读器。它用 Agent
活动、伪代码、检查结果和耗时分隔线组织阅读节奏；这些内容全部来自确定性的
本地显示模板，不会请求 AI 模型，也不会执行生成的代码。

> [!NOTE]
> 本项目是独立的社区项目，与 OpenAI 没有隶属、赞助或背书关系。Codex 和
> OpenAI 是其各自权利人的商标。

## 为什么使用 novel-agent？

- **默认留在本机**：书籍正文、路径和阅读进度不会被上传。
- **不调用模型或网络**：运行时不包含 OpenAI SDK、HTTP 客户端、遥测或更新检查。
- **可靠保存进度**：进度以原子方式写入 EPUB 旁边；未确认的批次会在重启后重现。
- **适合终端阅读**：支持彩色正文、命令补全、批次行数和伪代码密度设置。
- **支持 EPUB 2/3 正文**：按 spine 顺序读取无 DRM 的文本型 EPUB，也兼容常见旧式 HTML 内容。

## 环境要求

- Python 3.11 或更高版本
- 支持 Unicode 和 ANSI 颜色的终端
- 无 DRM 的文本型 EPUB 2 或 EPUB 3 文件

代码支持 Windows、macOS 和 Linux；GitHub Actions 会在 Windows、Linux 及多个
受支持的 Python 版本上运行测试。

## 快速开始

克隆或下载仓库后，在项目根目录创建独立环境：

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install .
novel-agent "C:\Books\我的书.epub"
```

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
novel-agent "/path/to/我的书.epub"
```

也可以使用等价的模块入口：

```bash
python -m novel_agent "/path/to/book.epub"
```

不带路径启动后，可以再用 `/novel <path>` 载入书籍。进程级参数可运行
`novel-agent --help` 查看；进入阅读器后输入 `/novelhelp` 查看交互命令。

## 阅读器命令

| 命令 | 作用 |
| --- | --- |
| `/novel <path>` | 载入或切换 EPUB；带空格的路径可以加引号。 |
| `/novelnext` | 确认当前批次、保存进度并显示下一批。 |
| `/novelsetspeed <N>` | 设置每批约 5–100 行正文可见行。 |
| `/novelsetcodelevel <N>` | 设置仅用于显示的伪代码密度：`0` 关闭，`3` 最密。 |
| `/novelstatus` | 显示章节、已确认百分比和状态文件路径。 |
| `/novelreset` | 连续输入两次，重置当前书籍进度。 |
| `/novelhelp` | 显示本地命令帮助。 |
| `/novelquit` | 保存并退出；`Ctrl+C` 也会尝试安全保存。 |

输入 `/` 会打开命令补全。修改速度或伪代码密度只影响下一批，不会重绘屏幕上
已经显示的批次。

## 进度与隐私

进度保存在 EPUB 同目录下的 `<书名>.novel-agent.json`。只有输入
`/novelnext` 后，当前批次才算已读。如果 EPUB 内容发生变化，程序会停止自动
恢复，而不是覆盖旧进度；连续执行两次 `/novelreset` 才会明确从新版文件开头开始。

运行时的第三方依赖只有
[`rich`](https://github.com/Textualize/rich) 和
[`prompt-toolkit`](https://github.com/prompt-toolkit/python-prompt-toolkit)。
正文仍可能出现在终端回滚记录中，Shell 历史可能保存输入过的路径，进度文件也会
包含书名和内容指纹，请按自己的隐私要求管理这些本地痕迹。

EPUB 在本地解析，但解析过程不运行在沙箱中，因此只应打开来源可信的书籍。
漏洞报告方式见 [SECURITY.md](SECURITY.md)。

## 当前能力边界

当前版本专注正文，不渲染图片、音频、CSS 版式、复杂表格或脚注跳转，也不会绕过
DRM。版本变化见 [CHANGELOG.md](CHANGELOG.md)。

## 参与开发

```bash
python -m venv .venv
# 使用当前 Shell 对应的命令激活环境。
python -m pip install -e ".[test]"
python -m pytest
```

项目采用 `src/` 布局：

```text
src/novel_agent/   应用与 EPUB 阅读逻辑
tests/             单元测试和集成式测试
.github/           CI 与贡献模板
```

提交改动前请阅读 [贡献指南](CONTRIBUTING.md)和[社区行为准则](CODE_OF_CONDUCT.md)。

## 许可证

项目采用 [MIT License](LICENSE) 开源。
