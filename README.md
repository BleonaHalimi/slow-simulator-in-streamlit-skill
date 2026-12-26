# Slow simulator in Streamlit skill

An agent skill for putting a slow or fragile engine (Julia, MATLAB, a solver, a large model) behind a [Streamlit](https://streamlit.io) app, without frozen pages or lost results. It isn't tied to any field.

![Two Streamlit apps running the same simulation. In the first, moving the slider during the simulation loses the result. In the second, a preview appears, the page stays usable and the result is kept.](docs/demo.gif)

The same app and the same slow simulation. On the left it runs in the page, and moving the slider loses the result. On the right is this skill's template.

| Skill | What it does |
| --- | --- |
| [`slow-simulator-in-streamlit`](skills/slow-simulator-in-streamlit/SKILL.md) | Gives an agent a tested template: a persistent worker process, warm-up, background jobs, Cancel and retry, and a disk cache that follows code edits |

It comes from building an MRI protocol learning tool, and covers problems that project had to solve:

- a first simulation that took 63 s, and 5 s after a warm-up;
- "finished without saving a result", which had four causes;
- pages that stayed blank while someone else simulated;
- old results shown after a code edit, also one in a helper module;
- a result lost because the user moved a slider before it came.

## Does it help?

Claude Code did three new tasks from ordinary requests that mentioned no problem: a page for a slow solver, a "Run all" button for an existing app, and a disk cache for a slow function. Each was run twice per model (Claude Sonnet 5.6 and Claude Haiku 5.5), with and without the skill.

| Runs that passed every check | With the skill | Without |
| --- | --- | --- |
| Page for a slow solver | **4 of 4** | 0 of 4 |
| "Run all" button | **4 of 4** | 0 of 4 |
| Disk cache | 4 of 4 | 4 of 4 |

- All eight failures were the same: the page was blocked until the engine had finished, 8 to 17 seconds. Everything else those pages did was right.
- The cache task shows no difference: both models did it well without the skill.
- Runs with the skill took about twice as long (3 minutes against 1.5).
- The author of the skill wrote the tasks and the checks, and 12 runs per side are few. [How it was tested](docs/evaluation.md).

## Install

```shell
npx skills add BleonaHalimi/slow-simulator-in-streamlit-skill
```

Or copy `skills/slow-simulator-in-streamlit/` into your agent's skills folder, such as `~/.claude/skills/` for Claude Code.

## Layout

```text
skills/slow-simulator-in-streamlit/
├── SKILL.md          the steps, and the rules if you change the worker
└── assets/template/  a small working app to copy, with its tests
```

## Test

```shell
pip install -r requirements-dev.txt
python -m pytest -q tests
cd skills/slow-simulator-in-streamlit/assets/template
python -m pytest -q
```

## Security

Read any skill before you install it, this one included: an agent follows its text and may run its scripts.

- The code in this repository makes no network requests, reads no credentials and sends no data anywhere.
- The template starts `engine.py` as a local process, and writes results and logs to `output/`. Its Streamlit settings accept connections from your own computer only. It has no login, so add one before you open it to anyone else.
- `tests/test_safety.py` runs on every change, and fails on network libraries, dynamic code, shell commands or hidden text.
- The skill never asks an agent to skip permission prompts or hide what it does.

If you find a security problem, report it privately under this repository's **Security** tab, if that is open, or open an issue without the details.

## Related skills

- [mri-bloch-simulation](https://github.com/BleonaHalimi/mri-bloch-simulation-skill)
- [honest-simulation-results](https://github.com/BleonaHalimi/honest-simulation-results-skill)
- [synthetic-anatomy-and-licences](https://github.com/BleonaHalimi/synthetic-anatomy-and-licences-skill)
- [mri-protocol-advisor](https://github.com/BleonaHalimi/mri-protocol-advisor-skill)

## Licence

MIT. See [LICENSE](LICENSE).
