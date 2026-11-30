# 第三方软件与内容权利

SignalDesk 自有源码按 [MIT](LICENSE) 授权。该许可不替代依赖、独立服务、字体、图片、新闻正文或其他第三方内容各自的许可。

## 应用直接依赖

以下依据当前锁定依赖对应的已安装包元数据核对；实际版本以 `uv.lock`、`frontend/package-lock.json` 和 `renderer/package-lock.json` 为准。源码仓库不提交虚拟环境、node_modules 或预编译原生库。下表是主要直接依赖说明，不是完整传递依赖清单或法律意见。

| 软件 | 用途 | 包声明的许可证 |
| --- | --- | --- |
| FastAPI | API | MIT |
| Uvicorn | ASGI 服务 | BSD-3-Clause |
| SQLAlchemy、Alembic | 数据访问与迁移 | MIT |
| psycopg、psycopg-binary | PostgreSQL 驱动 | LGPL-3.0-only |
| pgvector（Python 包） | 向量类型适配 | MIT |
| pydantic-settings | 配置读取 | MIT |
| HTTPX | HTTP 客户端 | BSD-3-Clause |
| feedparser | RSS/Atom 解析 | BSD-2-Clause |
| PyYAML、APScheduler | YAML 与调度依赖 | MIT |
| Trafilatura | 正文提取 | Apache-2.0 |
| argon2-cffi | 密码哈希 | MIT |
| python-multipart | 上传解析 | Apache-2.0 |
| lark-oapi | 可选飞书集成 | MIT |
| Next.js、React、React DOM | Web 界面 | MIT |
| lucide-react | 界面图标 | ISC |
| PptxGenJS | 可编辑 PPTX 导出 | MIT |
| Apache ECharts | 数据图形 | Apache-2.0 |
| sharp | 图片处理 | Apache-2.0 |
| @img/sharp-libvips-linux-x64 | sharp 使用的 Linux 原生库发行包 | LGPL-3.0-or-later |

开发依赖和传递依赖仍保留自己的许可。依赖升级、替换平台或分发二进制时，应重新检查所安装包的 `LICENSE`、`COPYING`、`NOTICE`、包元数据和上游说明；不要根据本表推断所有传递依赖都是 MIT。

## 二进制、容器与原生依赖

- `psycopg-binary` 和 sharp/libvips 的安装包可能包含其他原生库；其完整声明以实际发行包内文件和上游说明为准。
- 分发带有依赖的容器、独立前端、Python 环境或可执行包时，保留适用的第三方版权、许可证和 NOTICE，并履行 LGPL 等许可对相应组件提出的要求。仅附本项目 MIT 文本不能替代这些义务。
- PostgreSQL 服务端、pgvector 扩展、ntfy、Caddy、FFmpeg、LibreOffice、Poppler 是独立安装的软件，不因本仓库的 MIT 许可被重新授权。FFmpeg 等软件的许可还取决于发行版和编译选项。
- 通用发布打包器携带本项目的 `LICENSE` 和本文件；它不等于已完成所有平台或所有二进制依赖的合规认证。

主要参考：

- [PptxGenJS](https://github.com/gitbrent/PptxGenJS)
- [Apache ECharts](https://github.com/apache/echarts)
- [sharp](https://github.com/lovell/sharp) 与 [libvips](https://github.com/libvips/libvips)
- [Trafilatura](https://github.com/adbar/trafilatura)
- [Psycopg](https://github.com/psycopg/psycopg)
- [Next.js](https://github.com/vercel/next.js)、[React](https://github.com/facebook/react)、[Lucide](https://github.com/lucide-icons/lucide)

## 信息源、模型与素材

- RSS、网页、代码仓库和视频平台的可访问性，不等于其正文、图片或视频可以不受限制地商业再发布。采集、引用、展示和发布须分别遵守来源条款与法律。
- 模型服务的使用额度、输出条款与数据处理规则由部署者自行核对；开源仓库不提供模型账号、额度、API 密钥或额外购买授权。
- 项目中的引用与素材标记用于保留证据和来源，不自动授予内容权利。第三方截图、字体和素材须有适用授权。
- TrendRadar、RSSHub、Remotion 等调研对象不是本仓库默认嵌入的代码依赖；若自行引入，应独立评估相应版本的许可，不能沿用本项目 MIT 的结论。

## 可选插件与调研取舍

以下于 2026-11-30 核对上游；不是将上游代码重新许可为 MIT，也不代表已运行所有服务。

| 项目 | 上游许可 / 条款 | 本项目使用方式 |
| --- | --- | --- |
| [Presenton](https://github.com/presenton/presenton) | Apache-2.0 | 可选 HTTP 适配器；独立部署、token 与模型费用另配 |
| [PPTAgent](https://github.com/icip-cas/PPTAgent) | MIT | 调研参考；主分支接口变化，不作为默认运行依赖 |
| [glean](https://github.com/jaypetez/glean) | MIT | 参考来源/阶段/输出与首启体验，未替换现有架构 |
| [RSSHub](https://github.com/DIYgod/RSSHub) | 本次上游标识 AGPL-3.0 | 可接部署者授权的 feed URL，不将其源码嵌入 MIT 核心 |
| [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) | MIT；素材和声音另计 | 参考分段处理方式，不捆绑素材或模型服务 |
| [Remotion](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md) | 非 MIT；商业免费资格与员工规模有关 | 不作默认视频依赖；较大商业团队须自行核对许可 |
| [FFmpeg](https://ffmpeg.org/legal.html) | 默认 LGPL；GPL/nonfree/编码库改变义务 | 系统工具调用；自行分发二进制/容器前核对实际构建 |
| [Pluggy](https://pluggy.readthedocs.io/en/latest/) | MIT | 参考显式协议，当前不引入 hook 框架 |

视频插件生成的内容不自动获得新闻、图片、音色、音乐或模型输出的商业授权。依赖许可核对不替代部署者针对具体发行包的合规评估。
