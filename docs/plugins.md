# 插件与独立调试

目标是让口播和 PPT 开发者可以大改各自模块，而不必启动采集、研究和全部服务。宿主保留权限、事实核验、预算、内容版本与工件路径边界。

## 先离线重放，再接回工作流

安装锁定依赖：`uv sync --frozen`；内置 PPT 还需要 `npm --prefix renderer ci`。

```bash
uv run python -m scripts.stage_fixture --out storage/stage-input.json

# 不需要数据库、模型、Node 或 LibreOffice
uv run python -m backend.cli stage run export \
  --input storage/stage-input.json --out storage/stage-scripts \
  --outputs scripts,subtitles

# 仅重放内置 PPT，不运行研究/计划模型
uv run python -m backend.cli stage run ppt \
  --input storage/stage-input.json --out storage/stage-ppt --variant 90s
```

这些输入是明确标记的固定测试资料，不是真实新闻或模型质量测量。输入文件和输出目录已存在时拒绝覆盖；再次调试使用新路径。内容计划必须保留 60s、90s、5min 三种合法变体，即使单次只导出一个。

`--prompt-file` 读取最多 8000 字的附加 instruction；它不能替代事实/引用校验。内置 PPT 的版式由 `renderer/render.mjs` 实现，不会调用模型理解 prompt；要用 prompt 驱动外部制片，请选支持 instruction 的插件。内置口播重写会调用模型，必须额外明确 `--live`，仍受实例路由与预算约束。

## 第一个命令插件

创建本机 `plugins.local.json`，将路径改成自己 clone 的绝对路径：

```json
{
  "plugins": [{
    "id": "local-narration",
    "name": "本地口播措辞实验",
    "version": "1.0.0",
    "license": "MIT",
    "capabilities": ["narration"],
    "command": ["python3", "/absolute/path/to/SignalDesk/plugins/examples/narration_style.py"]
  }]
}
```

```bash
export SIGNALDESK_PLUGIN_CONFIG_FILE="$PWD/plugins.local.json"
uv run python -m backend.cli stage run narration \
  --input storage/stage-input.json --out storage/stage-narration \
  --plugin local-narration
```

示例只替换“但是 → 不过”，不联网、不产生声音、不添加事实。其目的是演示协议，不代表生成效果。接回生产链路时把工作流 `plugins.narration` 设置成已登记 ID，并启用额外口播重写；不要修改 Worker。

### JSON 协议

命令通过 stdin 接收一个 JSON 对象，stdout 只输出一个 JSON 对象；诊断写 stderr。argv 不经 shell 展开，不要把完整 shell 命令塞进字符串。不同能力使用明确 operation：

| 能力 | 输入关键字段 | 输出 |
| --- | --- | --- |
| `ppt` | `operation=render_presentation`、plan、report、variant、out、options | `{"files":[{"kind":"presentation","path":"…pptx","media_type":"application/vnd.openxmlformats-officedocument.presentationml.presentation"}]}` |
| `narration` | `operation=rewrite_narration`、plan、report、instruction | `{"plan": <完整 ContentPlan>}`，只能改 narration |
| `tts` | `operation=synthesize_audio`、plan、report、variant、out | files 数组，含真实音频文件和 audio media_type |

文件必须真实存在于宿主指定的输出目录；不能声明符号链接或越界路径。宿主重新验证计划、事实、数字与输出，不让插件直接写业务表。manifest 只由部署者通过环境变量指定，网页不能上传任意 executable/path。

**命令插件是部署者信任的本机代码，不是安全沙箱。** 最小环境、超时、输出限额和路径检查不能阻止一个恶意进程使用运行账号的其他权限。陌生插件应先独立审查、隔离运行；本项目不从市场自动下载执行。

## 可选 Presenton

[Presenton](https://github.com/presenton/presenton) 采用 Apache-2.0，是独立部署的软件，不是默认必需依赖。管理员可登记 `ppt` 能力的 HTTP 插件，固定其 `url` 与保存 token 的环境变量名 `token_ref`。宿主提交逐页 markdown 和 instructions；返回文件仍须经受控下载与工件验证。

Presenton 可能再次调用其配置的模型，因此不仅需要 SignalDesk 的 key，也可能需要独立服务 token、模型配置和费用授权。失败不会无声回退内置渲染器。本轮协议验证使用固定 HTTP 替身；没有启动真实服务时，不宣称实服务或生成质量已经验证。适配版本变化时先验证上游响应契约再升级。

## 视频与 TTS

内置 `video-compose` 的安装/卸载见 [工作流指南](workflow.md)。当前基础实现是 **实际幻灯片页面 + 实际音频 → FFmpeg MP4**，不是文生视频模型，也不自动上传发布。

开发者可用视频阶段重放一个 JSON：`{"frames":["/path/page.png"],"durations":[2.0],"audio":"/path/voice.wav"}`，再运行：

```bash
uv run python -m backend.cli stage run video \
  --input storage/video-input.json --out storage/video-output.mp4
```

页面、音频和 FFmpeg/ffprobe 缺失时必须失败。SRT 草稿不能替代音频。TTS 由部署者登记 command 插件，声音、素材、模型和编码器许可需单独核对；参见 [第三方声明](../THIRD_PARTY_NOTICES.md)。

## 模块所有权建议

- 采集：`backend/collectors/`，以 `ArticleInput/CollectionResult` 交接。
- 主题与兴趣：`backend/pipeline/topics.py`、`backend/scoring/`、`backend/preferences/`。
- 研究/计划：`backend/research/`、`backend/content/planner.py`，以 Pydantic 报告/计划交接。
- 口播：`backend/pipeline/narration.py` 或 narration 插件。
- PPT：`renderer/` 或 ppt 插件。
- 音频/视频：`backend/content/audio.py`、`video.py` 或 tts 插件。
- 编排：`backend/worker.py` 只消费已验证配置/契约；不要复制一套队列或预算逻辑。

一项变更先用离线输入与局部测试验证，再运行相应 DB/队列或浏览器连接测试。对外接口变更写明兼容与回退；不要为改版式要求同事重建数据库。
