# The plugin's folder in a project

`.flutter-knowledge/`, beside `pubspec.yaml`, holds what belongs to the plugin and nothing else:

| Place | What it holds | In git |
| --- | --- | --- |
| `config.yaml` | The packages the project chose and how much feedback agents write ([contract](../../flutter-init/references/configuration.md)) | Yes |
| `design/` | Reports of the plugin: `verification.md` with the pictures it links, `theme-mapping.md`, `evidence/`, `source-cache/` | Yes |
| `logs/` | Feedback on the plugin: `feedback.md` is the page to read, `feedback.jsonl` is what it is made from | No, its own `.gitignore` keeps it out |

What belongs to the app stays with the app: tests and stories in `test/`, the designs, briefs and reference pictures where the project has them, pictures for a moment in `build/`. An older project has some of this elsewhere: [move it](../../flutter-init/SKILL.md#move-an-older-project).

## Feedback on the plugin

You see what the people who improve the plugin can't: the moment a tool, a skill or a check gets in the way, or could have done more. Write a ticket right then, while you still have the exact words, and go on with the task. It is about the plugin, never about the app or your own code, and it is no place for notes to a later session, because none reads it.

Send it with the `plugin_feedback` tool. Without that tool, from inside the project:

```bash
node "<this skill's folder>/scripts/plugin_feedback.mjs" <<'EOF'
kind: improvement
part: package_source
weight: medium
title: package_source could take several packages in one call
happened: To choose between `dio` and `http` I called it twice, once for each, so one round trip more.
better: `package: dio, http` in one call, as `find` already takes several names.
EOF
```

| Kind | For |
| --- | --- |
| `bug` | It is broken, wrong or misleading. A check that reports correct code is one too |
| `improvement` | It works, but not as well as it could: too many steps, too slow, too long, unclear |
| `idea` | A case a tool could take too, a tool or a rule that is not there yet |
| `correction` | The user wanted it another way than a skill had you do it. Quote them |

Somebody who wasn't there has to be able to act on it. So one ticket is one thing, quotes the words, the call or the file, and says what would have been better rather than only what was wrong. Under the same title it counts as seen again.

The plugin notes some things itself, so they need no ticket unless you know more about them: a tool that fails, a script of the plugin that crashes, the calls the tools turn down, the conventions that new code broke and how often each tool was used.

### How much to write

`feedback` in `config.yaml` sets what is worth a ticket. A user who wants more or less of it means this line:

| Value | Worth a ticket |
| --- | --- |
| `all` | Everything you notice, small things too: what broke or misled you, what works but could be clearer, shorter or faster, and each idea for a tool, a case or a rule |
| `balanced`, also without the line | Whatever broke, misled you or cost you a detour, a false alarm too, and what works but would have made this task clearly shorter or surer another way: a case a tool could take too, a missing rule, a clearer text |
| `important` | Only what stopped you, led you to a wrong result or cost you minutes |
| `off` | Nothing, and the tool is not there |

## Reading it

`feedback.md` is one page with a table of all tickets, the heaviest first in each kind. For several projects together, and only for what was seen since a version of the plugin:

```bash
node "<this skill's folder>/scripts/plugin_feedback.mjs" report <project> <project> --from 2.14.0
```
