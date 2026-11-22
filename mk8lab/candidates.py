"""Offline candidate scoring and replication against read-only discovery captures."""

import bisect
import heapq
import math
import statistics
import struct
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

from .discovery import address, document, write_record
from .protocol import decode_object

FIELDS = ("forward_speed", "speed_cap", "position", "orientation", "velocity")
FLOATS = (struct.Struct("<f"), struct.Struct("<d"))
TURNING = ("left", "right")
STRAIGHT = ("accelerating", "coasting")
REQUIRED = ("stationary", *STRAIGHT, *TURNING)


class Run:
    def __init__(self, stream, reference, tolerance_ns):
        self.stream = stream
        self.reference = reference
        self.tolerance_ns = tolerance_ns
        self.header = decode_object(stream.readline())
        if self.header.get("record") != "discovery.header" or self.header.get("version") != 1:
            raise ValueError("expected a v1 discovery capture")
        self.plan = self.header["plan"]
        self.period_ns = round(self.plan["interval_ms"] * 1_000_000)
        self.index = defaultdict(list)
        self.phases = []
        for phase, definition in enumerate(self.plan["phases"]):
            self.phases.extend([phase] * definition["samples"])
        footer = False
        while line := stream.readline():
            offset = stream.tell() - len(line)
            record = decode_object(line)
            if footer:
                raise ValueError("unexpected records after the discovery footer")
            if record["record"] == "discovery.footer":
                if record["samples"] != len(self.phases):
                    raise ValueError("discovery footer disagrees with the sample plan")
                footer = True
            if record["record"] != "discovery.read":
                continue
            sample = record["sample"]
            if (
                not 0 <= sample < len(self.phases)
                or self.phases[sample] != record["phase"]
                or not record["due_ns"] <= record["before_ns"] <= record["after_ns"]
            ):
                raise ValueError("invalid discovery observation")
            if "data_hex" in record and record["after_ns"] <= record["due_ns"] + self.period_ns:
                base, size = address(record["address"]), record["size"]
                self.index[self.key(base, size)].append((sample, offset, base))
        if not footer:
            raise ValueError("incomplete discovery capture")

    def key(self, base, size):
        for module in self.header["modules"]:
            start = address(module["base"])
            if start <= base and base + size <= address(module["end"]):
                return ("module", module["name"], module["build_id"], base - start, size)
        return ("session", self.header["layout"]["session"], base, size)

    def observations(self, key):
        rows = []
        expected_size = key[-1]
        previous = -1
        for sample, offset, base in self.index.get(key, []):
            if sample <= previous:
                raise ValueError("duplicate or out-of-order reads of a capture chunk")
            previous = sample
            self.stream.seek(offset)
            read = decode_object(self.stream.readline())
            data = bytes.fromhex(read["data_hex"])
            if len(data) != expected_size:
                raise ValueError("unexpected discovery read size")
            midpoint = (read["before_ns"] + read["after_ns"]) // 2
            rows.append((sample, read["phase"], midpoint, data, base))
        return rows

    def reference_pairs(self, rows):
        pairs = {}
        for field, (source, times, values) in self.reference.items():
            matches = []
            for index, (_, _, host_ns, _, _) in enumerate(rows):
                slot = bisect.bisect_left(times, host_ns)
                neighbors = [i for i in (slot - 1, slot) if 0 <= i < len(times)]
                if neighbors:
                    nearest = min(neighbors, key=lambda i: abs(times[i] - host_ns))
                    if (
                        values[nearest] is not None
                        and abs(times[nearest] - host_ns) <= self.tolerance_ns
                    ):
                        matches.append((index, nearest))
            # Retain one read per independent reference point.
            unique = {}
            for index, point in matches:
                distance = abs(times[point] - rows[index][2])
                if point not in unique or distance < unique[point][0]:
                    unique[point] = (distance, index)
            pairs[field] = (
                source,
                [(index, values[point]) for point, (_, index) in unique.items()],
            )
        return pairs


def references(path):
    result = {}
    if path is None:
        return result
    for field, series in document(path).items():
        if field not in FIELDS or not isinstance(series, dict):
            raise ValueError("unknown reference field")
        source, points = series.get("source"), series.get("points")
        if not isinstance(source, str) or not source.strip() or not isinstance(points, list):
            raise ValueError("reference series needs a source and timed points")
        times, values = [], []
        previous = -1
        for point in points:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError("reference points must be [host_monotonic_ns, value] pairs")
            timestamp, value = point
            if type(timestamp) is not int or timestamp <= previous:
                raise ValueError("reference timestamps must increase")
            previous = timestamp
            if value is None:
                times.append(timestamp)
                values.append(None)
                continue
            if type(value) not in (int, float) or not -1e100 <= value <= 1e100:
                raise ValueError("reference value is outside the supported finite range")
            times.append(timestamp)
            values.append(value)
        result[field] = source, times, values
    return result


def phase_stats(phases, rows, values, epsilon):
    readings = defaultdict(list)
    changes = defaultdict(list)
    brackets = []
    intervals = []
    previous = None
    previous_change_ns = None
    for (sample, phase, host_ns, _, _), value in zip(rows, values, strict=True):
        scenario = phases[phase]["scenario"]
        readings[scenario].append(value)
        if previous is not None and previous[:2] == (sample - 1, phase):
            delta = value - previous[2]
            changes[scenario].append(int(delta > epsilon) - int(delta < -epsilon))
            if abs(delta) > epsilon:
                brackets.append(host_ns - previous[3])
                if previous_change_ns is not None:
                    intervals.append(host_ns - previous_change_ns)
                previous_change_ns = host_ns
        else:
            previous_change_ns = None
        previous = (sample, phase, value, host_ns)

    stats = {}
    for scenario, series in readings.items():
        steps = changes[scenario]
        count = len(steps)
        stats[scenario] = {
            "samples": len(series),
            "adjacent_pairs": count,
            "median": statistics.median(series),
            "max_abs": max(map(abs, series)),
            "span": max(series) - min(series),
            "rise": steps.count(1) / count if count else None,
            "fall": steps.count(-1) / count if count else None,
            "stable": steps.count(0) / count if count else None,
        }
    timing = {
        "changed_pairs": len(brackets),
        "median_changed_pair_width_ns": statistics.median(brackets) if brackets else None,
        "median_between_detected_changes_ns": statistics.median(intervals) if intervals else None,
    }
    return stats, timing


def temporal_scores(stats, epsilon):
    if any(stats.get(scenario, {}).get("adjacent_pairs", 0) < 2 for scenario in REQUIRED):
        return {}
    idle, accel, coast, left, right = (stats[name] for name in REQUIRED)
    scores = {}
    moving = [accel, coast, left, right]
    active = [1 - phase["stable"] for phase in moving]
    cruise = stats.get("cruise")
    plateau = cruise is None or (
        cruise["adjacent_pairs"] >= 2
        and cruise["stable"] >= 0.5
        and cruise["median"] >= accel["median"] - epsilon
    )
    if idle["stable"] >= 0.75 and idle["span"] <= 4 * epsilon:
        if idle["max_abs"] <= 4 * epsilon and accel["median"] > idle["max_abs"] + epsilon:
            if accel["rise"] >= 0.5 and coast["fall"] >= 0.5 and plateau:
                scores["forward_speed"] = (accel["rise"] + coast["fall"]) / 2
        if min(active[:2]) >= 0.5 and max(active[2:]) >= 0.5:
            scores["position"] = statistics.mean(active)
        if idle["max_abs"] <= 4 * epsilon and max(active) >= 0.5:
            scores["velocity"] = statistics.mean(active)
        if min(active[2:]) >= 0.5 and max(active[:2]) <= 0.25:
            scores["orientation"] = statistics.mean(active[2:])
    stable_cap = all(
        phase["median"] > epsilon and phase["stable"] >= 0.75 and phase["span"] <= 4 * epsilon
        for phase in stats.values()
    )
    if stable_cap:
        medians = [phase["median"] for phase in stats.values()]
        if max(medians) - min(medians) <= 4 * epsilon:
            scores["speed_cap"] = min(phase["stable"] for phase in stats.values())
    return scores


def candidate(rows, phases, expected, pairs, epsilon, max_abs, binary, offset):
    values = [binary.unpack_from(row[3], offset)[0] for row in rows]
    peak = max(map(abs, values))
    if peak <= epsilon or not all(
        math.isfinite(value) and abs(value) <= max_abs for value in values
    ):
        return {}
    stats, timing = phase_stats(phases, rows, values, epsilon)
    scored = {}
    for field, score in temporal_scores(stats, epsilon).items():
        source, matches = pairs.get(field, (None, []))
        correlation = None
        if len(matches) >= 3:
            observed, reference = zip(*[(values[i], value) for i, value in matches], strict=True)
            if len(set(observed)) > 1 and len(set(reference)) > 1:
                reference_scale = max(map(abs, reference))
                try:
                    correlation = statistics.correlation(
                        [value / peak for value in observed],
                        [value / reference_scale for value in reference],
                    )
                except statistics.StatisticsError:
                    # Scaling can collapse nearly identical floating-point observations.
                    pass
        scored[field] = {
            "address": hex(rows[0][4] + offset),
            "temporal_score": score,
            "coverage": {
                name: stats.get(name, {}).get("samples", 0) / count
                for name, count in expected.items()
            },
            "phases": stats,
            "observed_timing": timing,
            "correlation": correlation,
            "reference_source": source,
            "reference_pairs": len(matches),
        }
    return scored


def _rank(hit):
    # Rank phase agreement first. Correlation can help prioritize ties.
    observations = hit["observations"]
    return (
        len(observations),
        min(item["temporal_score"] for item in observations),
        hit.get("repeated_condition_contrast", False),
        statistics.mean(abs(item["correlation"] or 0) for item in observations),
    )


def cap_contrast(observations, runs, epsilon):
    by_condition = defaultdict(list)
    for observation in observations:
        condition = runs[observation["run"]].plan["condition"]
        phases = observation["phases"]
        cap = statistics.median(phase["median"] for phase in phases.values())
        by_condition[condition].append(cap)
    stable = sorted(
        (min(values), max(values))
        for values in by_condition.values()
        if len(values) >= 2 and max(values) - min(values) <= 4 * epsilon
    )
    contrast = len(stable) >= 2 and stable[-1][0] - stable[0][1] > 4 * epsilon
    return dict(by_condition), contrast


def analyze(
    paths: list[Path],
    reference_paths,
    output: Path,
    limit,
    epsilon,
    max_abs,
    tolerance_ms,
    min_coverage,
):
    if (
        not 1 <= limit <= 1000
        or not 1e-30 <= epsilon < max_abs <= 1e100
        or not 0 <= tolerance_ms <= 1000
        or not 0 < min_coverage <= 1
    ):
        raise ValueError("invalid discovery analysis limits")
    if reference_paths and len(reference_paths) != len(paths):
        raise ValueError("provide one reference file per capture, or omit references")
    if len({path.resolve() for path in paths}) != len(paths):
        raise ValueError("provide distinct capture files")
    with ExitStack() as stack:
        runs = [
            Run(
                stack.enter_context(path.open("rb")),
                references(reference_paths[i] if reference_paths else None),
                round(tolerance_ms * 1_000_000),
            )
            for i, path in enumerate(paths)
        ]
        first = runs[0].header
        game_fields = ("synthetic", "program_id", "game_version", "game_build_id")
        capture_ids = set()
        for run in runs:
            if (
                run.header["main_build_id"] != first["main_build_id"]
                or any(run.header["game"].get(key) != first["game"].get(key) for key in game_fields)
                or run.header["system"]["build"] != first["system"]["build"]
            ):
                raise ValueError("analyze repeat runs with matching game and emulator identities")
            capture_id = (run.header["layout"]["session"], run.header["start_ns"])
            if capture_id in capture_ids:
                raise ValueError("duplicate discovery capture")
            capture_ids.add(capture_id)

        expected = []
        for run in runs:
            counts = defaultdict(int)
            for phase in run.plan["phases"]:
                counts[phase["scenario"]] += phase["samples"]
            expected.append(counts)

        heaps = {field: [] for field in FIELDS}
        totals = {field: 0 for field in FIELDS}
        keys = dict.fromkeys(key for run in runs for key in run.index)
        serial = 0
        for key in keys:
            pages = [run.observations(key) for run in runs]
            for i, rows in enumerate(pages):
                coverage = defaultdict(int)
                for _, phase, _, _, _ in rows:
                    coverage[runs[i].plan["phases"][phase]["scenario"]] += 1
                if any(
                    coverage[name] / count < min_coverage for name, count in expected[i].items()
                ):
                    pages[i] = []
            pairs = [run.reference_pairs(rows) for run, rows in zip(runs, pages, strict=True)]
            for binary in FLOATS:
                for offset in range(0, key[-1] - binary.size + 1, binary.size):
                    matches = defaultdict(list)
                    for i, (run, rows) in enumerate(zip(runs, pages, strict=True)):
                        if len(rows) < 3 * len(REQUIRED):
                            continue
                        scored = candidate(
                            rows,
                            run.plan["phases"],
                            expected[i],
                            pairs[i],
                            epsilon,
                            max_abs,
                            binary,
                            offset,
                        )
                        for field, evidence in scored.items():
                            matches[field].append({"run": i, **evidence})
                    for field, observations in matches.items():
                        totals[field] += 1
                        location = (
                            {
                                "module": key[1],
                                "module_build_id": key[2],
                                "offset": hex(key[3] + offset),
                            }
                            if key[0] == "module"
                            else {"session": key[1], "address": hex(key[2] + offset)}
                        )
                        hit = {
                            "location": location,
                            "type": "f32" if binary.size == 4 else "f64",
                            "byte_order": "little",
                            "observations": observations,
                            "repeat_runs": len(observations),
                        }
                        if field == "speed_cap":
                            medians, contrast = cap_contrast(observations, runs, epsilon)
                            hit["run_medians_by_condition"] = medians
                            hit["repeated_condition_contrast"] = contrast
                        entry = (_rank(hit), serial, hit)
                        serial += 1
                        if len(heaps[field]) < limit:
                            heapq.heappush(heaps[field], entry)
                        else:
                            heapq.heappushpop(heaps[field], entry)
        result = {
            "version": 1,
            "synthetic": first["game"]["synthetic"],
            "main_build_id": first["main_build_id"],
            "emulator_build": first["system"]["build"],
            "runs": [
                {
                    "capture": str(path),
                    "condition": run.plan["condition"],
                    "session": run.header["layout"]["session"],
                    "available_chunks": len(run.index),
                    "reference": str(reference_paths[i]) if reference_paths else None,
                }
                for i, (path, run) in enumerate(zip(paths, runs, strict=True))
            ],
            "settings": {
                "limit": limit,
                "epsilon": epsilon,
                "max_abs": max_abs,
                "reference_tolerance_ms": tolerance_ms,
                "min_coverage": min_coverage,
            },
            "verified_fields": [],
            "hypotheses": list(FIELDS),
            "unresolved_candidates": {
                field: {
                    "total": totals[field],
                    "ranked": [item[2] for item in sorted(heap, reverse=True)],
                }
                for field, heap in heaps.items()
            },
        }
    with output.open("x", encoding="utf-8") as stream:
        write_record(stream, result)
