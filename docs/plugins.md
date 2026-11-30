# 插件开发与离线调试

SignalDesk 支持脱离数据库、采集器与前端，独立重放 **脚本导出、PPT 渲染、口播重写、TTS 与视频合成** 阶段，方便快速迭代版式或接入自定义插件。

## 离线重放单个阶段

安装好 Python 依赖（`uv sync --frozen`）与渲染器依赖（`npm --prefix renderer ci`）后，可先生成一份离线夹具，再重放任意阶段：

```bash
# 1. 生成离线测试输入（不访问网络或数据库）
uv run python -m scripts.stage_fixture --out storage/stage-input.json

# 2. 仅导出脚本与字幕草稿（无需 Node / LibreOffice）
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles

# 3. 仅重放内置横竖版 PPT 渲染
uv run python -m backend.cli stage run ppt \
  --input storage/stage-input.json --out storage/stage-ppt --variant 90s
```

为避免误覆盖已有输出，重放命令要求 `--out` 指向尚不存在或空目录；输入 `ContentPlan` 需包含 `60s`、`90s`、`5min` 三种变体。

- **PPT 调试**：内置版式位于 `renderer/render.mjs`（PptxGenJS + ECharts + Sharp）。
- **口播重写调试**：通过 `--prompt-file` 传入附加提示词（上限 8000 字），加上 `--live` 参数可按实例配置的模型与预算在线调用重写。

## 编写命令行插件

仓库自带了一个极简口播插件示例 [`plugins/examples/narration_style.py`](../plugins/examples/narration_style.py)。在本地创建 `plugins.local.json`（将命令路径替换为你的本机绝对路径）：

```json
{
  "plugins": [
    {
      "id": "local-narration",
      "name": "本地口播措辞实验",
      "version": "1.0.0",
      "license": "MIT",
      "capabilities": ["narration"],
      "command": ["python3", "/absolute/path/to/SignalDesk/plugins/examples/narration_style.py"]
    }
  ]
}
```

通过环境变量加载配置并单独测试：

```bash
export SIGNALDESK_PLUGIN_CONFIG_FILE="$PWD/plugins.local.json"
uv run python -m backend.cli stage run narration \
  --input storage/stage-input.json --out storage/stage-narration \
  --plugin local-narration
```

确认效果后，在 **工作流** 配置中将 `plugins.narration` 设为 `local-narration` 并开启「额外口播重写」即可接入主流程。

### 子进程 JSON 协议

命令行插件通过 `stdin` 接收单条 JSON 请求，并在 `stdout` 输出单条 JSON 响应（诊断日志请写入 `stderr`）。命令以参数数组形式直接执行，不经过 shell 解析。

| 能力 | 请求关键字段 | 响应格式 |
| --- | --- | --- |
| `ppt` | `operation="render_presentation"`, `plan`, `report`, `variant`, `out`, `options` | `{"files": [{"kind": "presentation", "path": "…pptx", "media_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}]}` |
| `narration` | `operation="rewrite_narration"`, `plan`, `report`, `instruction` | `{"plan": <完整 ContentPlan>}`（不可篡改 `scene.id`、时长或事实引用） |
| `tts` | `operation="synthesize_audio"`, `plan`, `report`, `variant`, `out` | `{"files": [{"kind": "audio", "path": "…wav", "media_type": "audio/wav"}]}` |

安全与校验约定：
- 插件返回的所有文件路径必须位于宿主传入的 `out` 目录内（禁止符号链接或越界路径），且不能越过宿主对 `fact_ids`、数值和内容版本的校验。
- 插件配置文件由部署者在服务端通过 `SIGNALDESK_PLUGIN_CONFIG_FILE` 指定，网页端无法上传或执行任意可执行文件；命令插件属于受信任的本机代码，接入第三方插件前请先做代码审查。

## 接入 Presenton（可选 PPT 服务）

如果你希望使用 [Presenton](https://github.com/presenton/presenton)（Apache-2.0）替代内置渲染器，可将其作为独立服务部署后，在插件配置中登记 `ppt` 类型的 HTTP 插件，并配置好 `url` 与承载访问令牌的环境变量名 `token_ref`。宿主会提交逐页 Markdown 与指令，并对返回文件进行落盘校验；失败时直接报错，不会静默回退到内置渲染器。

## 视频合成调试

启用内置 `video-compose` 插件后，系统会将渲染出的实际幻灯片页面与关联音频（上传音频或 TTS 插件产物）通过 FFmpeg 合成 MP4。

也可以直接构造一个包含页面和音频路径的 JSON（`{"frames": ["/path/page.png"], "durations": [2.0], "audio": "/path/voice.wav"}`）进行单步调试：

```bash
uv run python -m backend.cli stage run video \
  --input storage/video-input.json --out storage/video-output.mp4
```

## 模块分工参考

- **采集**：`backend/collectors/`（输出 `ArticleInput` / `CollectionResult`）
- **主题与评分**：`backend/pipeline/topics.py`、`backend/scoring/`、`backend/preferences/`
- **研究与计划**：`backend/research/`、`backend/content/planner.py`
- **口播与媒体**：`backend/pipeline/narration.py`、`backend/content/audio.py`、`backend/content/video.py`
- **PPT 渲染与插件**：`renderer/`、`backend/plugins/`
