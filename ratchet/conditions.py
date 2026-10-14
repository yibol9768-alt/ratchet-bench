"""Public condition names and their compatibility mapping."""
CONDITIONS = {
    "solo": {"runner": "harness", "internal": "solo", "note_style": "plain"},
    "oracle": {"runner": "harness", "internal": "oracle", "note_style": "plain"},
    "relay": {"runner": "harness", "internal": "chain", "note_style": "plain"},
    "compaction": {"runner": "harness", "internal": "chain", "note_style": "compact"},
    "record": {"runner": "harness", "internal": "chain", "note_style": "transcript"},
    "memory": {"runner": "memory", "internal": "memory_run", "note_style": None},
}

def normalize_condition(name):
    try:
        return CONDITIONS[name].copy()
    except KeyError:
        raise ValueError(f"unknown condition {name!r}; choose one of {', '.join(CONDITIONS)}") from None
