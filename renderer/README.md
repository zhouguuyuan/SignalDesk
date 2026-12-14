# SignalDesk Renderer

A Node 22 presentation renderer. It accepts `{plan, report}` JSON input and generates editable PPTX files and matching visual assets in the given output directory (it makes no external network requests while running).

```bash
node renderer/render.mjs --input /absolute/input.json --out /absolute/outputdir --variant 90s
```

`--variant` supports `60s`, `90s` (default), and `5min`, and generates the following in the output directory:

- `presentation/landscape.pptx`: editable 16:9 landscape PPTX
- `presentation/portrait.pptx`: editable 9:16 portrait PPTX
- `assets/cover.png`: cover image rendered with Sharp
- `assets/benchmark-comparison.png`: comparison chart generated with ECharts when the report contains comparable benchmark data

The command writes `{files: [{kind, path, media_type, size}]}` to `stdout` and diagnostics to `stderr`.
