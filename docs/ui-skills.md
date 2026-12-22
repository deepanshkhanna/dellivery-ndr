# UI v2 skills and dependency decisions

Treat this as a shelf, not an install list. The shipped client still uses the existing same-origin Flask HTML/CSS/JS runtime. **Zero new runtime packages in the research phase.** The applicable design and review material is available inside this repo. Other names below are references, not installed integrations. No third-party hook, plugin, MCP connection, external test account, or global configuration was added.

## Active, project-local

| Entry | Provenance and scope |
| --- | --- |
| Dellivery UI | Project-authored product constraints and handoff procedure in [.agents/skills/dellivery-ui](../.agents/skills/dellivery-ui/SKILL.md). Enterprise evidence states and accessibility override generic visual suggestions. |
| Anthropic frontend-design | [Official source, pinned](https://github.com/anthropics/skills/tree/c82f95bc9d46711013adb11f692bcd915f559ce0/skills/frontend-design). Guide and Apache-2.0 LICENSE.txt copied from that revision into [.agents/skills/frontend-design](../.agents/skills/frontend-design/SKILL.md). Use the typography/layout critique and two-pass design review; no generic hero or unsupported customer metrics. |
| Vercel Web Interface Guidelines | [Official agent entry](https://github.com/vercel-labs/agent-skills/blob/18e8440f8e9eebe072fe1617bf19af957e942a97/skills/web-design-guidelines/SKILL.md) pins [the Vercel rules](https://github.com/vercel-labs/web-interface-guidelines/blob/434b7f91364665f2f733b310ec54809bf8f37937/command.md). MIT rules and license included with a project-authored [offline review adapter](../.agents/skills/dellivery-web-guidelines/SKILL.md); upstream bytes verified against SHA-256 d246b026f4f29b5823a9cc857f9edf3d2507002e055e32040cadeaf3b38e0234. No installer or update hooks copied. |
| Playwright | Existing [OpenAI curated skill](https://github.com/openai/skills/tree/49f948faa9258a0c61caceaf225e179651397431/skills/.curated/playwright) remains installed locally with LICENSE/NOTICE; SKILL.md text matched the official revision. The existing synthetic/installed-Chrome procedure in [the browser harness](../tests/ui/README.md) takes precedence over installing tools. |
| Safety and QA | Existing Dellivery backend QA and security review skills remain unchanged. Use real semantic assertions, keyboard/reduced motion, long Indic chat and an independent cold read, not just attractive screenshots. |

## Reference shelf (not installed)

| Requested name | Source and useful principle |
| --- | --- |
| Taste / anti-slop / design-taste-frontend | [Taste v2.6.0 design-taste-frontend](https://github.com/Leonxlnx/taste-skill/blob/v2.6.0/skills/taste-skill/SKILL.md). Anti-slop describes the design objective here, not a separate verified package. Start from a job-specific composition, not a hero plus KPI cards. No upstream command hooks imported. |
| GPT Taste, High-End Visual Design | [Taste Classics](https://github.com/Leonxlnx/taste-skill-classics). Critique typography, restrained color and alignment; don't bring premium-consumer styling to the recovery ledger. |
| Full Output Enforcement | [Historical v2.1.0 output skill](https://github.com/Leonxlnx/taste-skill/blob/v2.1.0/skills/output-skill/SKILL.md). Do not treat the old name as a current install. Quality gate: no dead controls, TODO visuals, or static placeholders presented as a live product. |
| Design-to-Code / design handoff | [Official Figma guide](https://github.com/figma/mcp-server-guide/blob/main/skills/figma-design-to-code/SKILL.md) if a Figma design exists; no connection enabled. [Anthropic design-handoff](https://github.com/anthropics/knowledge-work-plugins/blob/main/design/skills/design-handoff/SKILL.md). Record tokens, intent, data source, interaction states and keyboard behavior alongside approved frames. |
| QA / "Don't Underestimate QA" | Exact named upstream for the latter is unverified; not installed or relabeled. [Anthropic webapp-testing](https://github.com/anthropics/skills/tree/main/skills/webapp-testing) is a separately identified reference. Use the project's existing browser harness first; no opaque server helper. |
| Agent Browser | [Official Vercel skill](https://github.com/vercel-labs/agent-browser/blob/4afc37cda839e2b6c6811c8967cfea98e8193492/skills/agent-browser/SKILL.md). Browser automation alternative, not a second installed runner. Only consider if the existing synthetic Playwright run cannot test a specific interaction. No personal profile, credentials or live TMS for visual QA. |

## Motion / rendering candidates: runtime selection deferred

| Candidate | Primary source | Decision for this desk |
| --- | --- | --- |
| Motion Primitives | [ibelick/motion-primitives](https://github.com/ibelick/motion-primitives/tree/120f64f) | Reference transitions; not an installed agent skill. No React runtime needed for a filter transform. |
| React Bits | [DavidHDev/react-bits](https://github.com/DavidHDev/react-bits/tree/7fe3934) | Study individual examples only. Do not adopt display-heavy interactions or add React speculatively. |
| Magic UI | [Official skill](https://github.com/magicuidesign/magicui/blob/5d3a45fb3d0d9470b31a252f54344307a497e08b/skills/magic-ui/SKILL.md) | Component research for metric transitions; no registry installer. |
| Motion / Framer Motion | [Official Motion AI kit](https://motion.dev/docs/ai-kit) and [official docs](https://motion.dev/docs). | Native CSS/WAAPI first. Consider Motion only if an approved transition is substantially simpler and passes performance/reduced-motion checks. No AI kit installer or MCP. |
| GSAP | [Official skills](https://github.com/greensock/gsap-skills/tree/aed9cfd3277740755f6bfc1155c7aa645403b760) | Timeline candidate only for a justified sequence. Do not add alongside Motion for the same behavior. |
| Lenis | [Official skill](https://github.com/darkroomengineering/lenis/blob/69cddc533a749830b65c654820fb00fec14874b8/skills/lenis/SKILL.md) | Skip smooth-scroll interception. Native scrolling, focus restoration and touch ergonomics matter more in an exception list. |
| Three.js / React Three Fiber / Drei | [three.js](https://github.com/mrdoob/three.js/tree/7b091ad), [R3F](https://github.com/pmndrs/react-three-fiber/tree/d23a8b4), [Drei](https://github.com/pmndrs/drei/tree/cde4f6a). | No 3D requirement. No official repo-level Codex skill verified for these versions. No renderer, React canvas, or shader dependency. |

If a library becomes necessary after visual approval, nominate one behavior, compare a native prototype, pin its version/license, measure transferred size and CPU on a representative mobile viewport, then test keyboard/reduced-motion fallback. Do not approve packages solely because a skill or component exists.

Two licensing/source distinctions matter. React Bits public components carry MIT with the Commons Clause; this project has not acquired or copied the Pro kit. Verify each component's license before reuse. [ibelick/skills](https://github.com/ibelick/skills) is a separate author's skill collection with UI baseline, accessibility and motion-performance guidance; it is **not** an official Motion Primitives skill. Both are references, not installations.
