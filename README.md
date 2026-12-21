<!-- repository-brand:start -->
<p align="center"><img src=".github/assets/repository-cover.jpg" alt="RATCHET" width="100%"></p>
<p align="center"><strong>Interactive evaluation of knowledge handoff between agents.</strong></p>
<p align="center"><a href="https://ratchet-bench.pages.dev">Website</a> · <a href="https://arxiv.org/abs/2611.18642">Paper (arXiv)</a> · <a href="https://github.com/yibol9768-alt/ratchet-bench">Code</a> · <a href="https://github.com/yibol9768-alt/ratchet-bench/issues">Issues</a></p>
<!-- repository-brand:end -->

<pre>
██████╗  █████╗ ████████╗ ██████╗██╗  ██╗███████╗████████╗
██╔══██╗██╔══██╗╚══██╔══╝██╔════╝██║  ██║██╔════╝╚══██╔══╝
██████╔╝███████║   ██║   ██║     ███████║█████╗     ██║
██╔══██╗██╔══██║   ██║   ██║     ██╔══██║██╔══╝     ██║
██║  ██║██║  ██║   ██║   ╚██████╗██║  ██║███████╗   ██║
╚═╝  ╚═╝╚═╝  ╚═╝   ╚═╝    ╚═════╝╚═╝  ╚═╝╚══════╝   ╚═╝
</pre>

**Agents cannot hand over what they have not yet understood.**

RATCHET is an interactive benchmark of hidden-rule worlds. An agent plays a *life* in a world whose rules nobody tells it,
then leaves a note of at most **300 characters** for the next agent, which meets the same rules in a different starting
situation and sees only the note. RATCHET measures how much of what an agent learns survives that handoff.

- 56 core worlds in six themes (grid, machine, craft, tool, care, trade), each with 16 starting situations, a solver, a
  designer's note that states the whole rule within 300 characters, and a list of graded facts.
- Six conditions that isolate where knowledge is lost (below).
- A Python package with no dependencies beyond the standard library; it talks to any OpenAI-compatible endpoint.
- A static website with a leaderboard, a cost × performance chart, replays of every model, and every world playable in
  the browser on the same engine the models were evaluated on.
- Per-life results for six models (more than 25,000 lives).

> **Preprint:** [arXiv:2611.18642](https://arxiv.org/abs/2611.18642) · **Interactive website:** [ratchet-bench.pages.dev](https://ratchet-bench.pages.dev)

## Results at a glance

Marks (0–5) averaged over lives 5–8. *Loss* is Memory − Relay with a 95% bootstrap interval over worlds; *share* is the
loss divided by what the model learns alone (Memory − Solo). Cost is tokens × the provider's public list price per life
of Relay; it is not what the runs cost us.

| Model | Solo | Relay | Memory | Oracle | Loss [95% CI] | Share | $ / life | Worlds |
|---|---:|---:|---:|---:|---|---:|---:|---:|
| GPT-6 Astra | 2.21 | **4.12** | 4.57 | 4.99 | 0.44 [0.24, 0.66] | 19% | 0.106 | 56 |
| GPT-6.1 Sol | 1.96 | **3.77** | 4.41 | 4.96 | 0.64 [0.31, 0.96] | 26% | 0.022 | 56 |
| GPT-5.6 Terra | 1.41 | **2.40** | 3.07 | 4.68 | 0.67 [0.45, 0.89] | 40% | 0.056 | 56 |
| GPT-5.6 Luna | 1.30 | **1.94** | 2.52 | 4.61 | 0.59 [0.35, 0.84] | 48% | 0.019 | 56 |
| GPT-6 Luna | 1.25 | **1.87** | 2.13 | 4.62 | 0.26 [0.07, 0.46] | 30% | 0.003 | 56 |
| DeepSeek V4.1 Flash | 1.24 | **1.79** | 2.27 | 4.91 | 0.48 [0.27, 0.69] | 46% | 0.047 | 56 |

Every model loses at the handoff. On the worlds where the loss is largest, letting the writer of each note read the full
record of earlier lives (Compaction relay) recovers about half to four-fifths (44–83%, depending on how those worlds are chosen) of the loss for the two strongest models with the same 300
characters, and when the screen names the rule that ended a life, the loss disappears.

**Derived worlds (analysis split).** Each derived world copies a core world and changes one thing: when a rule ends a life or
refuses an action, the screen names that rule. For GPT-6.1 Sol, on the parents where it loses at least one mark (Memory − Relay,
lives 5–8):

| Derived worlds | Pairs | Parent loss | Derived loss |
|---|---|---|---|
| wave 3, every rule named (machine, craft) | 5 | 2.95 | 0.30 |
| wave 4, every rule named (machine, craft, tool, care, trade) | 7 | 1.93 | 0.15 |
| wave 4, only one rule named (4 parents, 9 worlds) | 9 | 3.31 | 1.34 |

With one rule named, the loss lands between the parent and the fully explained world on all four parents, and on each parent one
specific rule, named alone, removes nearly all of it. The live numbers for every model are on the website's paper page.

## The six conditions

| Condition | What the next life gets | Who plays | Isolates |
|---|---|---|---|
| **Solo** | nothing | a new agent, one life | the floor |
| **Relay** | a ≤300-character note written from the previous note and one life | a new agent per life | the handoff as used in practice |
| **Compaction relay** | a ≤300-character note written from the full record of all earlier lives | a new agent per life | repeated vs. one-time compression |
| **Record relay** | the full record, no note | a new agent per life | the cost of changing the agent |
| **Memory** | everything (one agent keeps its history) | the same agent, eight lives | nothing to hand over |
| **Oracle** | the designer's note | a new agent, one life | the ceiling |

Handoff loss decomposes as `M − R = (M − F) + (F − C) + (C − R)`: changing the agent, compressing once, compressing repeatedly.

## Quick start

```bash
pip install -e .

# play a world yourself in the terminal
ratchet-play worlds/core/T2/T2-005

# evaluate a model on one world (the key is read from the environment and never logged)
export MY_KEY=...
ratchet-run --world worlds/core/T2/T2-005 --condition relay \
  --base-url https://api.example.com/v1 --model my-model --key-env MY_KEY

# the full leaderboard protocol: 56 worlds x Solo, Oracle, Relay, Memory (about 3,250 lives; resumable)
ratchet-suite --split core --conditions solo,oracle,relay,memory \
  --base-url https://api.example.com/v1 --model my-model --key-env MY_KEY --parallel 8
```

Defaults follow the paper: Solo and Oracle 5 lives per world; Relay, Compaction and Record relay 3 chains × 8
generations; Memory 3 runs × 8 lives; the score is the mean of lives 5–8. Use `--api responses` for endpoints that
only serve the Responses API and `--reasoning-effort` to set a reasoning level.

Offline tests (a fake model, no network):

```bash
python -m pytest -q        # or: python -m unittest discover -s tests
```

## The website

`site/` is a static website: no server, no build step, no tracking. The game runs the original Python engines in the
browser through [Pyodide](https://pyodide.org), so a person sees exactly the screens a model saw.

```bash
cd site && python -m http.server 8000      # then open http://localhost:8000
```

| Page | |
|---|---|
| `index.html` | live replay of two real chains on the same world, Relay against Compaction relay |
| `leaderboard.html` | ranking, cost × performance chart, eight-life curves, loss by theme |
| `play.html` | play any world, as a relay (hand over a note) or with memory |
| `replay.html` | step through any model's lives and notes, Relay next to Memory |
| `worlds.html` | every world, its mechanisms and each model's loss on it |
| `evaluate.html` | how to evaluate and submit a model |

Press `:` anywhere for the command palette (`play T2-005`, `replay sol T2-005`, `theme paper`), `1`–`7` to switch pages
and `j`/`k` to move through tables. Deploy the folder to any static host (Cloudflare Pages, Vercel, GitHub Pages).

## Repository layout

```
ratchet/            engines (one per theme), harness, memory runner, note grader, admission checks, CLI
worlds/core/        the 56 admitted worlds: world.json, facts.json, oracle_note.txt, ADMISSION.json
worlds/derived/     derived worlds for analysis (not part of the leaderboard)
worlds/MANIFEST.json  provenance, mechanisms, lengths and hashes of every world file
results/            lives.csv (one row per life), leaderboard.json, models.json (tokens, prices, costs)
site/               the website; site/data is generated from the results
tests/              offline tests
DATASHEET.md        datasheet for the dataset
croissant.json      Croissant metadata
```

## How a world is admitted

Every core world passes automatic checks before it is used: the solver wins every starting situation within the life
length; a random player never wins in thousands of lives; an agent told nothing fails and an agent given the designer's
note succeeds; the designer's note fits in 300 characters; and worlds in the same theme differ in their mechanisms.
See `ratchet/check_world.py` and `ratchet/check_set.py`.

## Adding a model to the leaderboard

Run the suite above and open an issue with the `runs/` directory it writes, the model's name, provider and reasoning
setting. We rerun a sample of worlds before adding an entry.

## Citation

```bibtex
@article{liu2026ratchet,
  title   = {Agents Cannot Hand Over What They Have Not Yet Understood},
  author  = {Yibo Liu},
  journal = {arXiv preprint arXiv:2611.18642},
  year    = {2026}
}
```

## License

Code: MIT (`LICENSE`). Worlds, notes and results: CC BY 4.0 (`LICENSE-DATA`).
