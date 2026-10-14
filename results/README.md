# Results

| File | Contents |
|---|---|
| `lives.csv` | one row per life of every run used in the paper |
| `leaderboard.json` | per-model summary: Solo, Relay, Memory, Oracle, handoff loss with 95% CI, share lost, exchange rate, goal rates, loss by theme, eight-life curves, decomposition where run |
| `models.json` | per-model token use per life, list prices with their source, and the resulting cost per life and per sequence |

## `lives.csv` columns

| Column | Meaning |
|---|---|
| `model` | model identifier as served by the provider |
| `reasoning_effort` | `high` for GPT models; empty when the endpoint has no such setting |
| `world` | world id, e.g. `T2-005`; ids above `-020` are derived worlds |
| `condition` | `solo`, `oracle`, `relay`, `compaction`, `record` or `memory` |
| `note_style` | for relay-type conditions: `plain`, `compact` (writer reads the full record), `transcript` (full record passed on), or one of the note-request variants `edit`, `evidence`, `ledger` |
| `note_limit` | note length limit in characters |
| `sequence` | chain or run index (0-based); for `solo` and `oracle` the index of the single life |
| `life` | generation or life within the sequence, 1–8 (1 for single lives) |
| `marks` | marks reached in that life, 0–5 (5 = all lit) |

The leaderboard score is the mean of `marks` over lives 5–8 of each sequence, averaged over sequences and then over worlds.
Solo and Oracle use the mean over all their lives.

## Coverage and exclusions

- Every GPT model: Solo, Oracle, Relay and Memory on all 56 core worlds.
- Compaction and Record relay: gpt-6.1-sol on all 56 worlds; gpt-6-astra and gpt-5.6-terra on their ten highest-loss
  worlds (Astra's compaction also on further worlds); DeepSeek on its ten highest-loss worlds.
- DeepSeek: the leaderboard uses worlds with all four main conditions (31 at the time of this release); its relay
  sequences are the first three chains of each world, to match the three memory runs.
- Runs whose log reports a transport error were excluded.
