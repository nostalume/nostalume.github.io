# [Nostalume](https://nostalume.github.io/)

[English](README.md) · [文稿和 PDF 规范](CONTRIBUTION.md)

这里是我的个人网站，收录写作、研究和创作工具。网站使用 Hugo 和 PaperMod。
Impasto 与 Noteloom 仍然在各自的仓库中维护。

## 本地预览

使用 Python 3.11 或更高版本、标准版 Hugo 0.172.4，以及 [go.mod](go.mod)
指定的 Go 版本或更高版本。构建脚本只依赖 Python 标准库。
有选中的 Typst 文稿时还需要 Typst 0.15.1、依赖包和固定版本的 Manus 模板。

```sh
python build.py
go test ./... -count=1
python -m unittest discover -s tests
hugo server
```

第一条命令读取 Noteloom 的一次公开提交和项目元数据，把选中的内容放入
`.generated/`，再生成 `public/`。只有 `public/` 中的文件用于部署。
单独运行 Hugo 会沿用上次准备好的内容。

终端会列出源文件、阅读地址和下载链接。首次运行显示选文，之后与本地上次成功准备的输入比较。
`Updated` 包括插图、附件或 PDF 变化，`Withdrawn` 表示从这次选文中撤下。
线上变化要等到部署成功。清单保留在 `.generated/selection.json`，不会随网站公开。

本地调试可运行 `python build.py --notes ../noteloom --offline`，
把示例路径换成本地 Noteloom 仓库。脚本读取已提交的 HEAD 并跳过项目查询。
首次使用 Hugo 仍需获取已锁定的主题。本地排版前请初始化文稿仓库的 Manus 子模块。
首次选入 Typst 入口后，联网运行一次 `python build.py --notes ../noteloom`，
缓存排版依赖和约 43 MB 的开放字体。之后可离线复用。无字体缓存的离线预览会提示使用本机字体，分页可能不同。
添加 `--prepare` 可以只准备输入。

## 选文与更新

- 在 Markdown 的 TOML 文件头中设置 `site = true`。默认进入 Writing。
  添加 `section = "research"` 可归入 Research。移除标记后，下次构建会撤下该文。
  为兼容已有链接，《狭义相对论》沿用原入口，显式设置 `site = false` 可撤下。
- 插图放在文章包的 `assets/` 中，其他附件用 `attachments` 逐项指定。
  PDF 通过 `type = "pdf"` 和 `document = "paper.pdf"` 引用。
  搜索覆盖网页文字，不提取 PDF 全文。绘画工程不参与站点构建。
- 在准备发表的 Typst 入口文件中加入 `#metadata((site: true)) <publication>`。
  默认进入 Research。网站按 Noteloom 提交中锁定的 Manus 版本编译，临时生成
  阅读页和当前 PDF。修改共享正文后，下次构建也会更新 PDF。
  撤稿请移除整条发表声明。损坏的稿件即使改成 `site: false` 也可能无法求值。
  不要在共享正文或模板中添加发表标记。
  对于复杂标题、译本和多个排版版本，可分别指定标题、日期和稳定的地址。
- [nostalume](https://github.com/nostalume) 名下带 `portfolio` 主题的公开非派生仓库会在更新时加入项目页。
  Impasto 和 Noteloom 为固定展示项目。
- [工作流](.github/workflows/site.yml) 对拉取请求运行检查。主分支推送、主分支手动运行
  和每日检查可以部署有变化的页面。其他仓库主动通知网站还需单独授权。

## Typst 示例

```typst
#metadata((
  site: true,
  slug: "free-field-en",
  date: "2026-01-20",
  title: "Free fields",
  summary: "A note on particle polarization and field equations.",
)) <publication>
```

除 `site` 外均可省略。默认读取文档中第一个简单的 `title` 元素，
缺省日期取入口文件最近一次提交的 UTC 日期。标题有特殊排版时请填写纯文字标题。
单版保持原有用法。详见[选文说明](CONTRIBUTION.md#typst-manuscripts)。

网站排版传入 `site=true` 和 `personal=false`。模板可据此切换[阅读版字体](CONTRIBUTION.md#reading-fonts)，保留本地打印版的原有设置。
缺少指定字体时，终端会列出需要核对的源文件和字体名。构建只读取已提交文件。请在发表前检查 PDF 可见内容和作者元数据。
这里保留当前阅读版，不保管每次构建的历史 PDF。

## 让多个版本共用阅读页

在英文和中文入口分别写一条发表声明。

```typst
// 英文入口
#metadata((site: true, slug: "free-fields", edition: "en")) <publication>
```

```typst
// 中文入口
#metadata((site: true, slug: "free-fields", edition: "zh")) <publication>
```

同一栏目中，两版共用 `/research/free-fields/`，可分别打开 `paper-en.pdf` 和 `paper-zh.pdf`。
版式也可以用 `manus`、`prx` 区分。搜索匹配各版标题与摘要，订阅中只出现一次。
安装了 Poppler 的 `pdfinfo` 时还会显示实际页数。只撤一版，其余链接继续有效。

已有的 `paper.pdf` 要继续可用时，给原入口显式填写原来的 `slug`，保留原入口不填 `edition`，
只给新增版本写 `edition`。默认标题、摘要与日期优先取原入口，否则按版本标识排序取第一版。
希望首发日期固定时，各入口使用同一个 `date`。各自成篇的文稿请使用不同的 `slug`。

## 在正文中互相引用

在 Noteloom 的 Markdown 中照常写 `[下一篇](../notes.md#results)` 或
`[中文稿](./paper.zh.typ)`。路径从原文件出发，网站自动换成阅读地址。
未选入的目标只显示链接文字。指向已撤版本的链接也会变成文字，即使同一作品仍有其他版本。
原文件移动后，记得更新原稿中的相对引用。引文不会触发选文，也不会改写 PDF 内部链接。

## 数学公式

行内用 `$...$` 或 `\(...\)`，独立公式另起一行，用 `$$...$$` 或 `\[...\]`。
Hugo 构建时生成 MathML，正文无需联网加载公式脚本。多行公式和支持的命令见[公式说明](CONTRIBUTION.md#mathematics)。

## 旧网址和订阅

部署时使用 `python build.py`。工作流按仓库名选择地址。在本地可以分别模拟两个位置。

```sh
python build.py --base-url https://nostalume.github.io/Nexus-Blog/
python build.py --base-url https://nostalume.github.io/
```

每次构建都会替换 `public/`。在项目地址构建时，旧网址直接提供页面。
在根地址构建时，[兼容脚本](legacy_urls.py) 为仍在发布的旧页面生成跳转，
保留原有分页和六个订阅地址。浏览器开启脚本时，跳转会保留查询参数和章节锚点。
旧 RSS 仍返回 XML，条目标识保持不变，链接指向当前阅读页。
《狭义相对论》归入 Research，旧文章订阅继续收录它，撤稿后同步移除。

直接运行 `hugo server` 只预览主题和正文。要验证旧地址，请用静态服务器打开
`python build.py` 生成的 `public/`，并让 `--base-url` 与预览地址一致。

## 署名

站点代码使用 [Apache 2.0](LICENSE)。[静物示例图](assets/impasto.png) 来自
[Impasto contributors, Impasto 0.5](https://github.com/nostalume/impasto) 的
《Poppies & Citrus》，使用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。
网站用 Hugo 调整尺寸并转换为 WebP。
