# Workflow and Configuration

SignalDesk's core pipeline uses a "fixed backbone + configurable stages" design: administrators maintain models, budgets, topics, and output toggles on the **Workflow** page, and team members can view the whole pipeline and the status of each job.

## Produce your first piece from scratch

1. Start a local or container instance as described in the [README](../README.md) and sign in with the generated `owner` account.
2. Open **Workflow**, select a model preset, enter the API key, confirm the daily budget, and save. Use "Test connection" to check that the target endpoint's `/models` list is reachable.
3. Choose feeds, the active topic (keywords / excluded terms), and the output stages to enable. RSS collection does not need a model key; research, content planning, and narration rewriting call the model for the corresponding route.
4. When candidate events appear in the trend radar, a member claims a topic and the worker runs research, planning, and the enabled export stages in order. If required configuration or tools (such as FFmpeg) are missing, the affected stage shows that it needs configuration or why it is blocked.
5. In the content studio you can fine-tune scene copy by hand, or add a prompt to rewrite only the narration before exporting. The system keeps previous versions and uses optimistic version locking on save so that concurrent editors do not overwrite each other.

## Model routing and budget control

Model routing follows a single precedence: **global default → intelligence / production group → per-task override**.

- **Intelligence group**: scoring (`scoring`) and evidence research (`research`).
- **Production group**: content planning (`content_plan`), narration rewriting, and single-scene regeneration (`scene_regeneration`).
- **Embedding**: an independent, optional route; vector retrieval stays disabled when it is not configured.

Presets supply default endpoints and reference prices for common models; custom models need input/output prices for daily budget control. An existing local plan gateway can be connected in `gateway_plan` mode and is routed directly after the budget is confirmed.

Instance configuration is managed by `backend/pipeline/config.py` and stored in `instance.json` with `0600` permissions. The API tells the frontend only whether a key is configured and never returns the plaintext. After a new configuration is saved, running jobs keep the routing snapshot taken when they started and new jobs read the latest version.

## Output stages and dependencies

| Stage / capability | Requirements | Behavior when disabled |
| --- | --- | --- |
| **Research** | Claimed event + an available intelligence model | The event stays claimed and research is not queued automatically |
| **Content plan** | A `ResearchReport` with confirmed facts | Stops after research; no plan is generated |
| **Extra narration rewrite** | Plan and report + a model or `narration` plugin | Keeps the default narration from the plan |
| **Script / subtitle drafts** | `ContentPlan` | Exports text and an estimated-timing SRT directly without calling the slide renderer |
| **Slide rendering** | `ContentPlan`, `ResearchReport` + built-in or external renderer | No PPTX is generated |
| **Page preview** | Slides + local LibreOffice / Poppler | The PPTX can still be downloaded; page preview is marked as needing configuration |
| **TTS voice-over** | A registered `tts` command plugin | Generates text only; no audio is synthesized |
| **Video composition** | `video-compose` plugin + real slide pages + audio + FFmpeg | No MP4 is composed |
| **Notifications** | Active topic, interest/credibility thresholds + ntfy / Feishu configuration | Content production is unaffected; only alerts are not sent |

Page previews and basic video composition target the `90s` variant by default; `60s` and `5min` also support full PPTX and script export.

## Switch to a non-AI topic

The built-in default topic is AI technology (with the major-event rules). You can add or switch to any topic in the workflow (such as `climate` or `opensource`) and set include terms, exclude terms, search expressions, tags, and the allowed source scope.

When you switch topics:
- Global source enablement is not changed; only the source scope used by the active topic is restricted.
- Existing historical events, manual tags, claim records, and produced content are fully preserved and remain visible when you open "All history" in the radar.

## Built-in video plugin (`video-compose`)

After `video-compose` is installed on the **Plugins** page in the secondary navigation, a video composition stage is attached to the end of the workflow automatically, and the required slide and page preview outputs are enabled with it.

During composition, the content studio's linked uploaded audio (or audio produced by a configured TTS plugin) is combined with the actually exported slide pages into an MP4 through FFmpeg. Uninstalling the plugin only stops future video generation and does not affect previously generated work. To develop or connect a custom command-line/HTTP plugin, see [Plugins and offline debugging](plugins.md).
