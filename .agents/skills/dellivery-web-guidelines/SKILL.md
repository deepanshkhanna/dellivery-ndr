---
name: dellivery-web-guidelines
description: Review the Dellivery frontend against a pinned offline snapshot of Vercel Web Interface Guidelines.
---

Review the requested UI surface using [the bundled Vercel rules](references/guidelines.md). Apply relevant rules to the local stack, not as a mandate to adopt React, Next.js, or other dependencies. For each blocking finding record the visible symptom, file or screen, keyboard or pointer reproduction, and expected behavior. Inspect rendered output; a static finding is not proof of a pass. Use the product's accessibility, privacy, consent and state-truth requirements where generic advice conflicts.

The local adapter is project-authored. The MIT-licensed rule text is verbatim from vercel-labs/web-interface-guidelines at 434b7f91364665f2f733b310ec54809bf8f37937, the revision explicitly referenced by the official Vercel agent skill. The license is adjacent. Use the local snapshot; updating it is a separate review. Do not run upstream installers or hooks.
