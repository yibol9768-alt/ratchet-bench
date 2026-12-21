# Datasheet for RATCHET

Following *Datasheets for Datasets* (Gebru et al., 2021).

## Motivation

**For what purpose was the dataset created?**
Agents that work beyond one context window, or in teams, pass their work to a successor as a short written summary.
RATCHET measures how much of what an agent has learned survives that handoff. It provides interactive worlds whose rules
must be discovered by acting, a fixed protocol that compares a chain of agents linked by notes with a single agent that
keeps its history, and the per-life results of six models.

**Who created it and who funded it?** Yibo Liu (Beijing University of Posts and Telecommunications).

## Composition

**What do the instances represent?**
A *world* is a small interactive environment with hidden rules, presented as a text screen. The agent replies with actions;
marks (0–5) show its progress. Six themes differ in how a rule shows itself: grid (movement on a map), machine (dials,
buttons and lamps), craft (combining inputs), tool (staged commands that take effect on commit), care (keeping a quantity
inside a band) and trade (dealing with parties that follow social rules).

**How many instances are there?**
56 core worlds (10 per theme, 6 for care), each with 16 starting situations. 33 derived worlds change one property of a core
world for analysis and are kept apart from the leaderboard: wave 3 (13 worlds) names the rule that ended a life, or adds a
mechanism; wave 4 (20 worlds) names every rule on parents in all five non-grid themes (11), or names only one of a parent's
rules (9).

**What does each instance consist of?**
`world.json` (the rules as engine parameters, the life length, the starting situations), `facts.json` (the facts a good
note should state, each with a multiple-choice question), `oracle_note.txt` (the designer's statement of the rules in at
most 300 characters) and `ADMISSION.json` (the results of the admission checks).

**Is there a label or target?** The score of a life is the number of marks reached (5 = all lit). Facts in notes are
graded right, wrong or absent by a reader model that sees only the note.

**Is any information missing?** DeepSeek V4.1 Flash has all four main conditions on 31 of the 56 worlds so far. Runs cut
by network failures were excluded and are listed in `results/README.md`.

**Are there recommended splits?** `core` (the leaderboard) and `derived` (analysis only). There is no training split;
the worlds are meant for evaluation.

**Does the dataset contain data that might be considered confidential or offensive, or that relates to people?**
No. All names in the worlds are randomly generated pseudo-words. The notes in the results were written by models.

## Collection process

**How was the data acquired?**
Worlds were written by a language-model coding agent from a written specification of each theme's mechanism library, then
checked automatically and sampled by hand. Each world must pass: a solver wins every starting situation within the life
length; a random player never wins over thousands of lives; an agent told nothing fails and an agent given the designer's
note succeeds; the designer's note fits in 300 characters; worlds in the same theme do not share their mechanisms.
Worlds that failed were rewritten or dropped (four care worlds were dropped).

**Model results.** Each model played through an OpenAI-compatible endpoint with the system prompt shown in
`site/data/meta.json`. GPT models used reasoning effort `high`. Token counts were recorded for every call.

**Over what timeframe?** September–October 2026.

## Preprocessing

Results were reduced to one row per life (`results/lives.csv`): model, world, condition, note style and limit, sequence,
life and marks. Private details of the infrastructure (endpoints, keys, hostnames, paths) were removed and the release is
scanned for them automatically.

## Uses

**Intended uses.** Evaluating how well an agent's knowledge survives a short written handoff; comparing memory, summary and
compaction strategies for long-running or multi-agent systems; studying cumulative learning in artificial agents.

**Uses to avoid.** RATCHET is not a measure of human ability or of general intelligence. The worlds are synthetic and do not
represent real tasks; results should not be read as predictions of performance in deployment. The worlds should not be used
for training models that are then evaluated on them.

## Distribution and maintenance

Code is released under MIT and data under CC BY 4.0. The repository will be public once the preprint is out. Corrections
and new model results are tracked through issues; each release records the hash of every world file in
`worlds/MANIFEST.json`, so results can always be tied to the exact worlds they were measured on.

## Known limitations

- Notes are graded by a single reader model; a human audit of a sample is in progress.
- DeepSeek covers part of the worlds so far.
- There is no human baseline yet.
- Costs on the leaderboard are list-price estimates from recorded token counts, not billed amounts.
