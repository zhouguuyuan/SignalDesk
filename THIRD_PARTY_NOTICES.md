# Third-Party Software and Content Rights

SignalDesk-owned source code is licensed under [MIT](LICENSE). That license does not replace the respective licenses of dependencies, separate services, fonts, images, news text, or other third-party content.

## Direct application dependencies

The table below was checked against the installed package metadata for the currently locked dependencies; actual versions are defined by `uv.lock`, `frontend/package-lock.json`, and `renderer/package-lock.json`. The source repository does not commit virtual environments, node_modules, or prebuilt native libraries. The table describes the main direct dependencies; it is not a complete list of transitive dependencies or legal advice.

| Software | Purpose | License declared by the package |
| --- | --- | --- |
| FastAPI | API | MIT |
| Uvicorn | ASGI server | BSD-3-Clause |
| SQLAlchemy, Alembic | Data access and migrations | MIT |
| psycopg, psycopg-binary | PostgreSQL driver | LGPL-3.0-only |
| pgvector (Python package) | Vector type adapter | MIT |
| pydantic-settings | Configuration loading | MIT |
| HTTPX | HTTP client | BSD-3-Clause |
| feedparser | RSS/Atom parsing | BSD-2-Clause |
| PyYAML, APScheduler | YAML and scheduling | MIT |
| Trafilatura | Main-text extraction | Apache-2.0 |
| argon2-cffi | Password hashing | MIT |
| python-multipart | Upload parsing | Apache-2.0 |
| lark-oapi | Optional Feishu integration | MIT |
| Next.js, React, React DOM | Web interface | MIT |
| lucide-react | Interface icons | ISC |
| PptxGenJS | Editable PPTX export | MIT |
| Apache ECharts | Data graphics | Apache-2.0 |
| sharp | Image processing | Apache-2.0 |
| @img/sharp-libvips-linux-x64 | Linux native library distribution used by sharp | LGPL-3.0-or-later |

Development and transitive dependencies keep their own licenses. When upgrading dependencies, changing platforms, or distributing binaries, recheck the installed packages' `LICENSE`, `COPYING`, `NOTICE`, package metadata, and upstream notes; do not infer from this table that all transitive dependencies are MIT.

## Binaries, containers, and native dependencies

- The `psycopg-binary` and sharp/libvips packages may include other native libraries; their complete notices are defined by the files inside the actual distributions and the upstream documentation.
- When distributing containers, standalone frontends, Python environments, or executable packages that include dependencies, keep the applicable third-party copyrights, licenses, and NOTICE files, and meet the requirements that licenses such as the LGPL place on those components. Attaching only this project's MIT text does not replace these obligations.
- The PostgreSQL server, the pgvector extension, ntfy, Caddy, FFmpeg, LibreOffice, and Poppler are separately installed software and are not relicensed by this repository's MIT license. Licenses for software such as FFmpeg also depend on the distribution and build options.
- The generic release packager includes this project's `LICENSE` and this file; that does not amount to compliance certification for every platform or binary dependency.

Main references:

- [PptxGenJS](https://github.com/gitbrent/PptxGenJS)
- [Apache ECharts](https://github.com/apache/echarts)
- [sharp](https://github.com/lovell/sharp) and [libvips](https://github.com/libvips/libvips)
- [Trafilatura](https://github.com/adbar/trafilatura)
- [Psycopg](https://github.com/psycopg/psycopg)
- [Next.js](https://github.com/vercel/next.js), [React](https://github.com/facebook/react), [Lucide](https://github.com/lucide-icons/lucide)

## Sources, models, and assets

- Being able to access RSS feeds, web pages, code repositories, and video platforms does not mean their text, images, or videos may be republished commercially without restriction. Collection, quotation, display, and publication must each comply with the source's terms and the law.
- Deployers must check model service quotas, output terms, and data processing rules themselves; the open-source repository provides no model accounts, quotas, API keys, or additional purchase authorization.
- Citations and asset labels in the project preserve evidence and provenance; they do not grant content rights automatically. Third-party screenshots, fonts, and assets need applicable licenses.
- Projects researched such as TrendRadar, RSSHub, and Remotion are not code dependencies embedded in this repository by default; if you add them yourself, evaluate the license of that version independently instead of reusing this project's MIT conclusion.

## Optional plugins and research decisions

The following were checked against upstream on 2026-11-30. This does not relicense upstream code as MIT, and it does not mean every service has been run.

| Project | Upstream license / terms | How this project uses it |
| --- | --- | --- |
| [Presenton](https://github.com/presenton/presenton) | Apache-2.0 | Optional HTTP adapter; separate deployment, token, and model costs configured separately |
| [PPTAgent](https://github.com/icip-cas/PPTAgent) | MIT | Research reference; main-branch interfaces change, so it is not a default runtime dependency |
| [glean](https://github.com/jaypetez/glean) | MIT | Reference for sources/stages/outputs and first-run experience; the existing architecture was not replaced |
| [RSSHub](https://github.com/DIYgod/RSSHub) | Upstream marked AGPL-3.0 at the time of checking | Deployer-authorized feed URLs can be connected; its source is not embedded in the MIT core |
| [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) | MIT; assets and voices are separate | Reference for segmented processing; no assets or model services are bundled |
| [Remotion](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md) | Not MIT; free commercial use depends on company size | Not a default video dependency; larger commercial teams must check the license themselves |
| [FFmpeg](https://ffmpeg.org/legal.html) | LGPL by default; GPL/nonfree/codec libraries change the obligations | Invoked as a system tool; check the actual build before distributing binaries/containers yourself |
| [Pluggy](https://pluggy.readthedocs.io/en/latest/) | MIT | Reference for explicit protocols; no hook framework is adopted at present |

Content generated by the video plugin does not automatically gain commercial rights to news, images, voices, music, or model output. Dependency license checks do not replace the deployer's compliance assessment for a specific distribution.
