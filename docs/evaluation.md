# How the skill was tested

26 December 2026, with Claude Code, Claude Sonnet 5.6 and Claude Haiku 5.5, and Streamlit 1.68.

## Method

1. Two ordinary requests without the skill showed which faults agents make. The skill was rewritten around those, and tuned on the same requests. They are not part of the result.
2. Three new tasks, their checks and the exact version of the skill (commit `fdc1a65`) were fixed, with checksums, before the first run. The requests mention no symptom and no skill.
3. Each task ran twice per model with the skill installed and twice without, in an empty folder: 24 runs.
4. Hidden checks drove each app with Streamlit's `AppTest`, and each cache from separate processes.

## Result

| Task | Checks | With (each run) | Without (each run) |
| --- | --- | --- | --- |
| Page for a slow solver | 10 | 10, 10, 10, 10 | 9, 9, 9, 9 |
| "Run all" button in an existing app | 8 | 8, 8, 8, 8 | 7, 7, 7, 7 |
| Disk cache for a slow function | 10 | 10, 10, 10, 10 | 10, 10, 10, 10 |

The check that failed: after the button is pressed, the page's script must return within 2.5 seconds. Without the skill it took 8 to 17 seconds.

## What to keep in mind

- The author of the skill wrote the tasks and the checks. Two runs per cell are few.
- `AppTest` runs a page to its end. In a browser, a blocked page looks busy, and moving a widget stops the running script.
- The solver aborts its process for some inputs. All four pages made without the skill survived that too: they refused those inputs or ran the solver in a separate process.
- In one of the 12 runs with the skill (the cache), the agent didn't open it.
