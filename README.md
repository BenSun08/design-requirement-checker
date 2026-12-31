<a name="top"></a>
<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/banners/readme-dark.png">
    <img src="assets/banners/readme-light.png" width="100%" alt="设计开发要求核查 · Design Requirement Checker">
  </picture>
</h1>

<p align="center">
  <a href="#中文指南">简体中文</a> · <a href="#english">English</a>
</p>

<p align="center">
  对照清单核查 Word 要求，逐项追溯原文。<br>
  Check Word requirements against a market checklist and trace each match to its source.
</p>

<p align="center">
  <a href="https://github.com/BenSun08/design-requirement-checker/actions/workflows/ci.yml"><img alt="Source CI on main" src="https://github.com/BenSun08/design-requirement-checker/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/BenSun08/design-requirement-checker/releases"><img alt="Releases" src="https://img.shields.io/badge/Releases-Windows_x64-2459AE"></a>
  <a href="pyproject.toml"><img alt="Python 3.13" src="https://img.shields.io/badge/Python-3.13-306998"></a>
  <a href="LICENSE"><img alt="Apache License 2.0" src="https://img.shields.io/badge/License-Apache_2.0-16735D"></a>
</p>

<p align="center">
  <a href="#上手步骤">快速开始</a> · <a href="#quick-start">Quick start</a> ·
  <a href="#architecture">Architecture</a><br> <a href="#current-limitations">Limits</a> ·
  <a href="https://github.com/BenSun08/design-requirement-checker/issues">反馈 / Issues</a>
</p>

<p align="center">
  <strong>30 分钟，还是 <s>60 分钟</s>？<br>Which delay applies?</strong><br>
  <a href="assets/demo/walkthrough.gif">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="assets/demo/walkthrough-poster.png">
      <img src="assets/demo/walkthrough.gif" width="100%" alt="合成示例演示导入 DOCX、核查和切换证据。FD-GN36 retains 30 minutes. FD-GN37 has conflicting delays of 45 and 30 minutes.">
    </picture>
  </a><br>
  合成示例 · Synthetic data · <a href="assets/demo/walkthrough-poster.png">静态大图 / Still image</a>
</p>

## 中文指南

演示中的 FD-GN37 在两处分别写着 **45 分钟** 和 **30 分钟**。即使当前选中的一处与基准一致，整体仍提示描述有差异。核查工具保留两处原文，方便逐条复核。

文件在本机处理，应用不会上传或改写原始 `.docx`。

<details>
<summary><strong>看图判断 · 为什么 FD-GN36 显示“部分划线”和“描述一致”？</strong></summary>

[查看单项核查截图](assets/review.png)

检查基准要求收到启用信号后延时 **30 分钟**。右侧「文档原文」还保留了 ~~延时 60 分钟~~，但这段已被划除。「有效描述」保留了 30 分钟，与预期一致。

如果有效描述改为 45 分钟，而功能仍然匹配，结果可以同时是 **已配置** 和 **描述差异**。查看「匹配证据」中的其他位置，再判断是否需要修订。

</details>

### 上手步骤

| 选择版本 | 如何启动 |
| --- | --- |
| [v2.0.0 评估版](https://github.com/BenSun08/design-requirement-checker/releases/tag/v2.0.0) · 多市场 | Windows x64 内部评估。按发布说明核对 SHA-256、备份数据并完整解压应用包，保留同目录下的 `_internal`，运行 `DesignRequirementChecker.exe`。 |
| [main 源码](#quick-start) · 多市场 | 使用 Python 3.13，按下方系统对应的命令启动。截图和以下步骤适用于此版本。 |

1. **准备清单**　选择「当前市场」，在「检查项管理」中填写编号、检测短语和预期描述，保存基准。
2. **核查文档**　在「文档核查」中点击「选择 DOCX」，载入文件后点击「开始核查」。
3. **复核差异**　选择「仅异常」或搜索编号，逐处对比预期与实际内容。切换市场会保留文档并清空旧结果，请重新核查。

<details>
<summary><strong>如何理解“未配置”“待人工核查”和覆盖范围受限？</strong></summary>

- **未配置** 表示在已检查范围内没有找到符合条件的证据。原文仍可能包含未覆盖的内容。
- **已划除** 表示匹配到的要求已被划除。部分文字划线时，请同时查看有效描述。
- **待人工核查** 表示证据不足以判定配置状态。请打开 Word 核对原文。
- **覆盖范围受限** 表示检测到了无法完整处理的结构。即使列表中没有异常，也需要检查这些内容。

历史准确率尚未测量，Windows 离线普通用户环境的正式部署验证仍待完成。详见[已知限制](#current-limitations)。

</details>

<details>
<summary><strong>旧清单分给英国，为什么当前市场显示意大利？</strong></summary>

![市场切换后，文档保留，结果清空，等待重新核查](assets/market.png)

蓝色提示条记录旧清单的归属。「本次核查范围」显示当前选中的意大利市场，只有一项需要核查。

升级前请关闭应用，备份整个 `%APPDATA%\Design Requirement Checker` 目录。可以稍后再将旧清单分配给尚未使用的市场。旧版继续读取根目录中的基准，市场内的新修改不会同步回旧版。详见[升级与回退](#upgrade-and-rollback)。

</details>

参与开发可先看[环境配置](docs/engineering/development.md)、[验证命令](docs/engineering/testing.md)和[当前任务](docs/tasks.md#active-work)。[体验与性能计划](docs/plans/ux-performance.md)列出了验收标准，[交付记录](docs/history/desktop-polish.md)汇总了各版本的实测结果和验证范围。

## English

The desktop app reads local `.docx` files without uploading or modifying them.
It checks enabled requirements using exact phrases, conservative normalization
and aliases. In the demo, FD-GN37 appears twice, with delays of **45 minutes** and
**30 minutes**. Selecting the matching occurrence leaves the overall difference
visible so you can investigate both sources. The interface is in Chinese.

<details>
<summary><strong>Reading the screenshot · Why does the description match?</strong></summary>

[Open the single-item screenshot](assets/review.png)

The checklist specifies a **30-minute** delay. The source still shows
~~60 minutes~~, but that text is struck out. The active description retains
30 minutes, so the comparison reads **SAME**. If the active delay were
45 minutes and the function still matched, the result could be
**CONFIGURED + DIFFERENT**.

</details>

| In the app | How to read the result |
| --- | --- |
| 已配置 · CONFIGURED | Review the active evidence and check the description separately. |
| 未配置 · MISSING | No qualifying evidence was found within the checked scope. |
| 已划除 · STRUCK_OUT | Inspect the struck-out requirement in context. |
| 待人工核查 · UNRESOLVED | The status is unset. Review the evidence manually. |

Description comparison is independent (`SAME`, `DIFFERENT`, `NOT_COMPARED`).
If coverage is **LIMITED**, inspect excluded material in Word.
[Known limitations](#current-limitations) · [Validation evidence](docs/plan.md#6-validation-evidence-summary)

## Quick start

For a Windows x64 evaluation, download the
[v2.0.0 release](https://github.com/BenSun08/design-requirement-checker/releases/tag/v2.0.0).
It supports separate market checklists and shows conflicting and struck-out
passages in context.

Follow the release notes to check the ZIP's SHA-256 digest, back up the current
data folder and extract the full application into a new writable folder. Keep
`DesignRequirementChecker.exe` beside `_internal/`. The bundle includes its
own runtime.

You can also run the multi-market workflow from the repository root with
Python 3.13. The packaged build passed a synthetic Windows Server smoke test,
but offline target-PC acceptance is still pending.

**Windows · PowerShell**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m design_requirement_checker
```

**macOS · Terminal**

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m design_requirement_checker
```

1. Select a market (当前市场) and save your checklist in 检查项管理.
2. Open 文档核查, select a file (选择 DOCX) and run the check (开始核查).
3. Filter exceptions (仅异常) or search by code. Inspect each source location
   before deciding. Switching markets keeps the document and clears the results.

<details>
<summary><strong>Which market applies after switching checklists?</strong></summary>

![Italy is selected while the banner records a previous assignment to the UK](assets/market.png)

The blue notice records where the two legacy items went (UK). The scope
above the filters shows what the next run will check (Italy, one item).

</details>

### Upgrade and rollback

Before upgrading, close the app and back up the complete per-user data
directory. On Windows the usual location is
`%APPDATA%\Design Requirement Checker`. Under
`QStandardPaths.AppDataLocation`, each market stores `baseline.json` and
`baseline.json.bak` in `markets/<marketId>/`. The local market catalog lives in
`markets/catalog/index.json`. Application replacement preserves those
folders. An existing root-level `baseline.json` and `baseline.json.bak`
remain available for explicit assignment to an unused market or for
downgrade. Assignment can be deferred. An occupied destination is
protected. Deleting an assigned market removes its checklist and keeps
the completed assignment recorded. To roll back, close v2 and reopen
the retained v1 application. It reads only the root pair. Later edits
in a v2 market stay in its market pair.

The Git tag identifies source for a release. The Python package version
in `pyproject.toml` identifies this candidate as `2.0.0`. The baseline JSON and market
catalog each use their own `schemaVersion = 1`. These four identifiers
serve independent purposes.

## Architecture

```mermaid
flowchart TD
    UI["PySide6 workspace"] --> App["Application"]
    App --> Match["Matching"]
    App --> Adapter["DOCX adapter"]
    App --> Store["Baseline store"]
    Match --> Domain["Domain models"]
    Adapter --> Domain
    Store --> Domain
```

The [DOCX adapter](src/design_requirement_checker/docx_adapter.py) reads Word
structures. The [baseline store](src/design_requirement_checker/baseline_store.py)
owns local JSON files and recovery. See the [architecture rules](docs/constitution.md).

`__main__.py` is the composition root. Import and verification run off the
UI thread on `QThread` workers. Both paths suppress stale results.
Verification supports cooperative cancellation. Closing during import
waits asynchronously for the worker to exit.

## Development

After [setup](docs/engineering/development.md), use the project interpreter.
On Windows replace `.venv/bin/python` with `.\.venv\Scripts\python.exe`.

```sh
.venv/bin/python scripts/verify.py doctor
.venv/bin/python scripts/verify.py docs
.venv/bin/python scripts/verify.py all --base origin/main
```

See [testing](docs/engineering/testing.md) for focused suites and individual
checks, [review](docs/engineering/review.md) for risks and
[delivery](docs/engineering/delivery.md) for the PR workflow. CI runs on
macOS and Windows with Python 3.13. The production target is Windows 10/11 x64.

## Offline Windows development setup

End users should use the packaged Windows `.exe`. For development on an offline
Windows PC, manually run the `Build Windows offline development bundle` GitHub
Actions workflow and download its artifact. Transfer it with the matching
Git checkout and an official Python 3.13 x64 installer to the offline PC.
Full checks need Git, commit history and a local comparison base. Follow
`README-OFFLINE-INSTALL.txt` in the bundle for the offline dependencies,
running from source and local Windows PyInstaller packaging. Copy the entire
resulting `DesignRequirementChecker/` directory when transferring the packaged
application.

## Offline repository study pack

In GitHub, open **Actions → Build Repository Study Pack → Run workflow**.
Download the artifact ZIP named
<code>DesignRequirementChecker-<wbr>repository-study-pack</code>. Transfer the ZIP to the offline PC, extract it, and open `repository-study-pack/index.html`.

The generated pack is fully static and intended for offline company PCs:
no Internet, Python, Node.js, LLM/API key, browser extension or local server
is needed after extraction. It includes source-grounded guides, rendered
SVG diagrams, exercises and offline source references for the selected commit.
For a local build, a custom `--output` basename supplies the extracted folder
and ZIP name. The builder refuses to replace an existing archive.

The committed [.ua graph](.ua/meta.json) describes historical source commit
[`91d4a2138387`](https://github.com/BenSun08/design-requirement-checker/commit/91d4a2138387418e327e66f555b333c905af85af) (2026-11-04). The study pack
builds its source shelf and diagrams from the current checkout.

## Windows build

Windows artifacts are built **on Windows** via the manually triggered
`build-windows.yml` workflow (no macOS-to-Windows cross-compilation). The
target is Windows 10/11 x64. PyInstaller builds an **onedir** bundle
(`console=False`) carrying Python 3.13, Qt and native dependencies. The
intended installation is offline under a standard user account, without
target-side pip, updates to company Python 3.8 or system changes.
The workflow runs a synthetic import and verification with the executable
on a disposable GitHub-hosted runner before uploading the folder.

Source CI, Windows onedir packaging, artifact inspection, native GUI
acceptance and Task 7 deployment each have their own evidence. See
[the validation record](docs/plan.md#6-validation-evidence-summary).

## Documentation

Canonical project documentation (English; authority order
constitution > spec > plan > tasks):

- [docs/constitution.md](docs/constitution.md) — non-negotiable engineering
  principles, architecture boundaries, domain invariants and governance.
- [docs/spec.md](docs/spec.md) — product specification: requirements, domain
  semantics, UX behavior, current limitations and future features.
- [docs/plan.md](docs/plan.md) — engineering plan: stack, key decisions,
  completed milestones, validation evidence and roadmap.
- [docs/tasks.md](docs/tasks.md) — actionable work list: completed, deferred
  and backlog items with ready/done definitions.

Start with [AGENTS.md](AGENTS.md) for task-specific routes or the
[documentation map](docs/engineering/development.md#where-documentation-belongs)
for placement. See [active work](docs/tasks.md#active-work) for priorities and
the [desktop polish and performance plan](docs/plans/ux-performance.md)
for workloads and acceptance criteria. The [delivery record](docs/history/desktop-polish.md)
links each change to its measurements, limitations and post-merge CI.
See [history](docs/history/) for earlier evidence. [Validation guidance](docs/validation/historical-validation.md)
and [offline lessons](docs/study-pack/) are grouped by purpose.

The [v0.1 prototype](prototype/index.html) and the
[multi-market prototype](prototype/multi-market/index.html) preserve the
historical browser interactions and use sample data.

## Current limitations

- No measured historical accuracy (no independently labelled corpus supplied).
- No formal clean-machine / no-admin / offline Windows deployment matrix.
- No drag-and-drop import (file dialog only); no report export.
- No fuzzy, semantic or LLM matching (deterministic rules only, by design).
- Whole-cell joining is limited to the paragraphs of one reliably associated
  GN description cell. Other source spans remain inside their paragraph.
- The checker skips inline custom XML, embedded objects and Word
  compatibility alternatives. It marks coverage LIMITED and keeps matches
  on opposite sides separate. Review the skipped content in Word, even
  when one alternative contains ordinary text.
- Symbols and field markers interrupt matches. Wrapped custom XML blocks,
  rows and cells remain excluded. Affected tables require review. For
  conflicting compatibility layouts, locations use the fallback grid.
  See the [DOCX regression record](docs/history/verification-records.md#docx-candidate-findings).
- A potentially hidden intervening GN heading can prevent reliable
  description association. Review the source in Word. Uncertain strike
  formatting and ambiguous merged headers can also require manual review.
- No automatic engineering approval — a human reviewer decides.

Full list in [docs/spec.md §13](docs/spec.md); backlog in
[docs/tasks.md](docs/tasks.md).

[↑ 返回顶部 · Back to top](#top) · [English](#english) · [Apache 2.0](LICENSE)
