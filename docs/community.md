# Build with SignalDesk

Help a reader get from a public source to a useful, evidence-backed story. Start with a small improvement you can demonstrate on public or synthetic material.

## Suggested first contributions

These are proposals, not open or assigned GitHub issues. Check existing issues and discuss scope before starting.

| Outcome | Relevant files | Acceptance |
| --- | --- | --- |
| Make an offline export example easier to follow | `scripts/stage_fixture.py`, `docs/plugins.md` | A fresh user generates script/subtitle output without a database or model account; document the actual files produced |
| Document a source adapter with a public fixture | `backend/collectors/`, `config/sources.yaml`, `docs/customization.md` | Explain the adapter contract and add an offline example that respects public-source and SSRF boundaries |
| Improve the first editorial walkthrough | `README.md`, `README.zh-CN.md`, `docs/workflow.md` | Follow collection → claim → research → export with sanitized sample content; mark any provider-dependent step |

See [Contributing](../CONTRIBUTING.md) for development checks. Keep keys, private source material, and generated instance files out of reports.

## Share where the workflow fits

| Candidate channel | A useful contribution |
| --- | --- |
| [Self-hosted community](https://www.reddit.com/r/selfhosted/) | A real deployment walkthrough, prerequisites, and resource observations; check current community rules before posting |
| [Awesome Selfhosted](https://github.com/awesome-selfhosted/awesome-selfhosted) | Consider a listing only after checking fit, maturity, and its contribution requirements |
| [DEV Community](https://dev.to/) | Explain how source citations survive the transition from research to editable slides |

### Short introduction drafts

**Short:** SignalDesk is a self-hosted workspace for collecting public sources, researching evidence, and turning a story into editable slides and narration. The main workflow is fixed and its collection and output modules are replaceable. Model-backed production needs a configured provider; script export can be explored offline.

**Team-focused:** SignalDesk links public sources, evidence research, and content production into one clear workflow so a team can choose stories together and deliver editable landscape and portrait slides plus narration scripts. Collection and output modules are extensible; model-backed production is configured as needed, and script export can be tried offline first.

These are drafts for a future maintainer-led release, not a claim that a launch or listing has happened. Disclose your relationship to the project and share a useful example rather than asking for votes.

## A practical first month

1. **Week 1:** Have a new reader follow the quick start; fix the first concrete point of confusion.
2. **Week 2:** Publish one reproducible public-source-to-export example, including prerequisites and limitations.
3. **Week 3:** Turn real feedback into scoped issues with acceptance criteria; invite a small documentation or adapter contribution.
4. **Week 4:** Review aggregate GitHub traffic and returning feedback, then keep the channel that led to actual use.

Use [GitHub Traffic](https://docs.github.com/en/repositories/viewing-activity-and-data-for-your-repository/viewing-traffic-to-a-repository) within its available reporting window. Track successful onboarding and useful feedback alongside stars; no new telemetry is required.

Suggested repository description: `Self-hosted research and content workspace: public sources, evidence-backed stories, editable slides, and narration.`

Suggested topics: `self-hosted`, `rss`, `research`, `content-workflow`, `pptx`, `fastapi`, `nextjs`. These are metadata proposals, not applied settings.

## Editorial references

[uv](https://github.com/astral-sh/uv) informed the value → installation → example structure; [FastAPI](https://github.com/fastapi/fastapi) informed the run → inspect-result walkthrough. We adopt the navigation pattern, not their performance claims. [Finding users](https://opensource.guide/finding-users/) informs the workflow-first sharing approach.
