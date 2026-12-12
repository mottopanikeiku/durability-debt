# Durability Debt

Both records start at `0`. [Crash just after step 5](https://mottopanikeiku.github.io/durability-debt/#publish-7-5), before either process flushes a write. Can the result survive without its input?

```text
    Producer             Consumer
1   write source = 1
2   signal ready
3                        wait ready
4                        read source = 1
5                        copy 1 to manifest
```

Yes. The consumer reads the **visible** value, but each record can reach disk independently. The manifest can survive as `1` while the source rolls back to `0`. That breaks the recovery rule `manifest ≤ source`.

![Crash steps 0–7 by source flush timing. The three striped cells at steps 5 and 6 all admit the same failure: source 0, manifest 1. The fix has no striped cells.](assets/schedule-map.svg)

## What changes at step 6?

The two striped rows have the same first five instructions. Which process runs next matters:

- [Flush the manifest](https://mottopanikeiku.github.io/durability-debt/#publish-7-6): the result **must** survive. Its source still might not.
- [Flush the source](https://mottopanikeiku.github.io/durability-debt/#publish-6-6): both possible disk states recover, but step 5 was still unsafe.

[Move the source flush before the signal](https://mottopanikeiku.github.io/durability-debt/#fix-2-7) to close the window entirely. Now a consumer that sees “ready” can rely on the source surviving.

The explorer checks all five schedules of the original program under a two-preemption bound. Its 34 crash checks find **one distinct bad recovery outcome**, not a failure rate. The model uses independent atomic integer records, not a real filesystem. See the [model and bounds](docs/model.md) and the [saved witness and counts](results/launch/report.json).

## Run offline

Python 3.11 or newer, no dependencies:

```sh
python3 tools/build_site.py --output _site
```

Open `_site/index.html` directly. Use the arrow keys on the map to compare steps and schedules. With JavaScript off, follow a step link and expand its table.

`python3 tools/demo.py` prints the comparison. `python3 tools/check_baseline.py` checks the archived evidence and local links. Run tests with `python3 -m unittest discover -s tests -v`.

## Related work

[Further reading](docs/model.md#further-reading) covers persistent memory, filesystem crash testing and why real files need more than a data flush. [MIT license](LICENSE).
