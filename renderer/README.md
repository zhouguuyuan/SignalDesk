# SignalDesk Renderer

基于 Node 22 的演示文稿渲染器，接收 `{plan, report}` JSON 输入并在指定输出目录生成可编辑 PPTX 与配套视觉素材（运行过程中不发起外部网络请求）。

```bash
node renderer/render.mjs --input /absolute/input.json --out /absolute/outputdir --variant 90s
```

`--variant` 支持 `60s`、`90s`（默认）和 `5min`，会在输出目录中生成：

- `presentation/landscape.pptx`：16:9 横版可编辑 PPTX
- `presentation/portrait.pptx`：9:16 竖版可编辑 PPTX
- `assets/cover.png`：Sharp 渲染的封面图
- `assets/benchmark-comparison.png`：当报告包含可比较的 benchmark 数据时由 ECharts 生成对比图

命令行在 `stdout` 输出 `{files: [{kind, path, media_type, size}]}`，诊断信息输出到 `stderr`。
