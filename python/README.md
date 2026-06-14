# songbook_builder

Python reimplementation of the songbook generator. See [`../python-reimplementation-plan.md`](../python-reimplementation-plan.md) for the full design.

## Quick start

From this `python/` directory:

```
pip install -e .
python -m songbook_builder validate          # parse every song, report any errors
python -m songbook_builder list              # list configured songbooks (later phases)
python -m songbook_builder build             # build every songbook (later phases)
```

The package operates on the repository it sits inside: songs are read from `../songs/`, songbook definitions from `../songbooks.yaml`, output goes to `../output/`.

## Phase status

- Phase 1 — parser + model: in progress.
- Phase 2 — selector + config: not started.
- Phase 3 — transposer: not started.
- Phase 4 — HTML renderer: not started.
- Phase 5 — PDF renderer: not started.
