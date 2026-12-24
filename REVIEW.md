# Review instructions

Failure in this repo means an agent that follows the skills writes code that
breaks someone's app or their conventions, or a hook or script changes, blocks or
hides something in their project that it shouldn't. That's always Important.

- A claim about behavior needs a file and a line as evidence. For skill text,
  quote the lines that contradict each other or the rule that got lost.
- If a problem is part of a pattern, say so, so every case gets fixed.
- When text moves between skill files, check that every rule, exception and
  reason still exists, in one place.
- When a hook changes, check that the agent can still go on if the hook gets bad
  input or a tool it needs is missing.
- A change to a skill or reference needs benchmark results in the pull request.
- Skip `benchmark/out/`, lockfiles and anything CI already checks: links,
  frontmatter, manifests, matching hook declarations and the skill count.
- Wording and style are a Nit. Report five of those at most.
