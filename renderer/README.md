# SignalDesk Renderer

Node 22 渲染器读取 `{plan, report}` JSON，只把输入作为数据处理，不抓取报告中的 URL。

```bash
node renderer/render.mjs --input /absolute/input.json --out /absolute/outputdir
```

默认使用 `90s` 变体；可用 `--variant 60s` 或 `--variant 5min`。输出目录内生成：

- `presentation/landscape.pptx`：16:9 可编辑演示文稿
- `presentation/portrait.pptx`：9:16 重新布局的可编辑演示文稿
- `assets/cover.png`：Sharp 生成的封面
- `assets/benchmark-comparison.png`：仅当报告有带来源、可比较 benchmark 时生成

stdout 只输出 `{files:[{kind,path,media_type,size}]}`；诊断写入 stderr。PptxGenJS、ECharts 和 Sharp 由主线程在依赖安装阶段安装。
