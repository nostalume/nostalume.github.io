# Nostalume

[English](README.md) · [文稿和 PDF 规范](CONTRIBUTION.md)

这里是我的个人网站，收录写作、研究和创作工具。网站使用 Hugo 和 PaperMod。
Impasto 与 Noteloom 仍然在各自的仓库中维护。

## 本地预览

使用 Python 3.11 或更高版本、标准版 Hugo 0.172.4，以及 [go.mod](go.mod)
指定的 Go 版本或更高版本。构建脚本只依赖 Python 标准库。

```sh
python build.py
go test ./... -count=1
python -m unittest discover -s tests
hugo server
```

第一条命令读取 Noteloom 的一次公开提交和项目元数据，把选中的内容放入
`.generated/`，再生成 `public/`。只有 `public/` 中的文件用于部署。
单独运行 Hugo 会沿用上次准备好的内容。

本地调试可运行 `python build.py --notes ../noteloom --offline`，
把示例路径换成本地 Noteloom 仓库。脚本读取已提交的 HEAD 并跳过项目查询。
首次使用 Hugo 仍需获取已锁定的主题。添加 `--prepare` 可以只准备输入。

## 选文与更新

- 在 Markdown 的 TOML 文件头中设置 `site = true`。默认进入 Writing。
  添加 `section = "research"` 可归入 Research。移除标记后，下次构建会撤下该文。
  为兼容已有链接，《狭义相对论》沿用原入口，显式设置 `site = false` 可撤下。
- 插图放在文章包的 `assets/` 中，其他附件用 `attachments` 逐项指定。
  PDF 通过 `type = "pdf"` 和 `document = "paper.pdf"` 引用。
  站点仅索引介绍文字。Typst 源文稿和绘画工程不会自动编译或收录。
- [nostalume](https://github.com/nostalume) 名下带 `portfolio` 主题的公开非派生仓库会在更新时加入项目页。
  Impasto 和 Noteloom 为固定展示项目。
- [工作流](.github/workflows/site.yml) 对拉取请求运行检查。主分支推送、主分支手动运行
  和每日检查可以部署有变化的页面。其他仓库主动通知网站还需单独授权。

## 署名

站点代码使用 [Apache 2.0](LICENSE)。[静物示例图](assets/impasto.png) 来自
[Impasto contributors, Impasto 0.5](https://github.com/nostalume/impasto) 的
《Poppies & Citrus》，使用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。
网站用 Hugo 调整尺寸并转换为 WebP。
