"""Build a dependency-free teaching page from the finite reference model."""
import argparse
from dataclasses import asdict
import hashlib
from html import escape
import json
from pathlib import Path
import shutil
from string import Template
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from durability_debt.cases import cases
from durability_debt.explore import explore, replay_witness
from durability_debt.model import crash_versions, disk_image, enabled, initial_state, recover, step


def checkpoints(program, actors):
    """Enumerate every admitted crash image after each instruction boundary."""
    state = initial_state(program)
    result = []
    event = None
    for boundary in range(len(actors) + 1):
        images = []
        for versions in crash_versions(program, state, "cartesian"):
            disk = disk_image(program, state, versions)
            recovered, violations = recover(program, disk)
            images.append({"persisted_prefixes": list(versions), "disk": disk,
                           "recovered": recovered, "violations": list(violations)})
        result.append({
            "boundary": boundary, "event": event,
            "visible": {name: state.histories[index][-1]
                        for index, (name, _) in enumerate(program.initial)},
            "forced": {name: state.histories[index][state.forced[index]]
                       for index, (name, _) in enumerate(program.initial)},
            "signals": sorted(state.signals),
            "registers": [dict(registers) for registers in state.registers],
            "crash_images": images,
        })
        if boundary < len(actors):
            actor = actors[boundary]
            instruction = program.actors[actor][state.pc[actor]]
            event = {"actor": actor, "instruction": asdict(instruction)}
            state = step(program, state, actor)
    if enabled(program, state) or any(pc != len(actor) for pc, actor in zip(state.pc, program.actors)):
        raise ValueError("teaching trace must be a complete feasible schedule")
    return result


def scenario(program, trace, fixed=False):
    points = checkpoints(program, trace)
    flushes = {p["event"]["instruction"]["target"]: p["boundary"] for p in points
               if p["event"] and p["event"]["instruction"]["kind"] == "flush"}
    source = flushes["source"]
    failures = [p["boundary"] for p in points if any(i["violations"] for i in p["crash_images"])]
    prior = points[source - 1]["event"]["instruction"]["kind"]
    label = "Before ready is sent (fix)" if fixed else {
        "signal": "After ready is sent",
        "wait": "After the wait ends",
        "read": "After source is read",
        "copy": "After manifest is written",
        "flush": "After manifest is flushed",
    }[prior]
    return {
        "id": f'{"fix" if fixed else "publish"}-{source}', "program": program.name,
        "title": label, "actors": trace, "claims": [asdict(claim) for claim in program.claims],
        "focus_boundary": failures[-1] if failures else flushes["manifest"],
        "failure_boundaries": failures, "checkpoints": points,
    }


def scenario_data():
    programs = {program.name: program for program in cases()}
    unsafe = programs["publish_before_flush"]
    fixed = programs["flush_before_publish"]
    unsafe_result, fixed_result = explore(unsafe), explore(fixed)

    # Only the source flush can move: the consumer blocks until ready, then
    # executes in program order. Replay each insertion through the model.
    consumer = [1] * len(unsafe.actors[1])
    scenarios = [scenario(unsafe, [0, 0, *consumer[:i], 0, *consumer[i:]])
                 for i in range(len(consumer) + 1)]
    if len(scenarios) != unsafe_result["complete_schedules"] or fixed_result["complete_schedules"] != 1:
        raise ValueError("teaching traces do not cover the bounded schedules")
    witness = unsafe_result["first_witness"]
    example = scenarios[-1]
    replay_witness(unsafe, {**witness, "actors": example["actors"][:example["focus_boundary"]]})
    scenarios.append(scenario(fixed, fixed_result["seed_or_first_complete_schedule"], fixed=True))

    comparisons = []
    for label, result in (
        ("Publish first / producer-first trace", explore(unsafe, scheduling="seed")),
        ("Publish first / consumer-first trace", explore(unsafe, scheduling="seed", seed_order="consumer_first")),
        ("Publish first / joint exploration", unsafe_result),
        ("Flush first / joint exploration", fixed_result),
    ):
        comparisons.append({"label": label, **{key: result[key] for key in (
            "complete_schedules", "crash_evaluations", "unique_violating_observations")}})
    return {"schema": "durability-debt-teaching/2", "max_preemptions": unsafe_result["max_preemptions"],
            "source_sha256": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                              for path in (ROOT / "durability_debt/cases.py", ROOT / "durability_debt/model.py",
                                           ROOT / "durability_debt/explore.py")},
            "default_scenario": example["id"], "scenarios": scenarios, "comparisons": comparisons}


def event_label(event):
    if event is None:
        return "Initial state"
    instruction = event["instruction"]
    actor = "Producer" if event["actor"] == 0 else "Consumer"
    kind, target, value = instruction["kind"], instruction["target"], instruction["value"]
    if kind == "read":
        return f"{actor}: read {target} → {value}"
    if kind == "copy":
        return f"{actor}: copy {value} → {target}"
    operand = "" if value is None else f" = {value}"
    return f"{actor}: {kind} {target}{operand}"


def render_image_rows(images):
    rows = []
    for image in images:
        disk = image["disk"]
        violations = image["violations"]
        outcome = f'Fails: {disk["manifest"]} > {disk["source"]}' if violations else "Recovers"
        style = "bad" if violations else "good"
        rows.append(f'<tr class="{style}"><td>{disk["source"]}</td><td>{disk["manifest"]}</td>'
                    f'<td>{escape(outcome)}</td></tr>')
    return "".join(rows)


def schedule_map(data):
    """Each cell links to the same boundary in the plain HTML lesson."""
    rows = []
    for trace in data["scenarios"]:
        cells = []
        for point in trace["checkpoints"]:
            n = point["boundary"]
            bad = n in trace["failure_boundaries"]
            status = "failure possible" if bad else "all images recover"
            event = event_label(point["event"])
            label = escape(f'{trace["title"]}, step {n}. {event}: {status}')
            cells.append(f'<a class="{"risk" if bad else "clear"}" href="#{trace["id"]}-{n}" '
                         f'data-event="{escape(event)}" title="{label}" aria-label="{label}">{n}</a>')
        rows.append(f'<div class="schedule" data-schedule="{trace["id"]}">'
                    f'<span>{escape(trace["title"])}</span>{"".join(cells)}</div>')
    return "".join(rows)


def static_content(data):
    """Keep the complete lesson readable when JavaScript is unavailable."""
    sections = []
    for scenario in data["scenarios"]:
        points = []
        for point in scenario["checkpoints"]:
            n = point["boundary"]
            warning = ' <strong class="bad">Failure possible</strong>' if n in scenario["failure_boundaries"] else ""
            fragment = f'{scenario["id"]}-{n}'
            points.append(f'<details id="{fragment}"><summary id="table-{fragment}">'
                          f'{n}. {escape(event_label(point["event"]))}{warning}</summary>'
                          '<table><caption>Possible disk states at this step</caption>'
                          '<thead><tr><th>Source</th><th>Manifest</th><th>Recovery</th></tr></thead>'
                          f'<tbody>{render_image_rows(point["crash_images"])}</tbody></table></details>')
        sections.append(f'<section><h3>Source flush: {escape(scenario["title"])}</h3>{"".join(points)}</section>')
    return "".join(sections)


def comparison_rows(data):
    return "".join(f'<tr><th scope="row">{escape(row["label"])}</th>'
                   f'<td>{row["complete_schedules"]}</td><td>{row["crash_evaluations"]}</td>'
                   f'<td>{row["unique_violating_observations"]}</td></tr>'
                   for row in data["comparisons"])


def build(output):
    output = Path(output)
    if output.resolve() == (ROOT / "site").resolve():
        raise ValueError("choose an output directory other than the site source directory")
    data = scenario_data()
    output.mkdir(parents=True, exist_ok=True)
    for name in ("style.css", "app.js"):
        shutil.copyfile(ROOT / "site" / name, output / name)
    serialized = json.dumps(data, sort_keys=True, indent=2) + "\n"
    (output / "scenario.json").write_text(serialized, encoding="utf-8")
    embedded = json.dumps(data, sort_keys=True).replace("<", "\\u003c")
    template = Template((ROOT / "site/index.html").read_text(encoding="utf-8"))
    page = template.substitute(data=embedded, static_content=static_content(data),
                               schedule_map=schedule_map(data), comparisons=comparison_rows(data))
    (output / "index.html").write_text(page, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "_site")
    args = parser.parse_args()
    build(args.output)


if __name__ == "__main__":
    main()
