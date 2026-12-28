"""Offline adapter for exported client counters and the balance between study arms.

Input is OTLP/JSON metrics (one document, or one per line). Only the token and cost
counters are read; no result.usage, tool totals, prompts or identity attributes. A field
that cannot be established is None with a reason, never zero.
"""

import json
import math
import random
import re

METRICS = {"claude_code.token.usage": "token", "claude_code.cost.usage": "cost"}
INPUT_TYPES = ("input", "cacheRead", "cacheCreation")
TOKEN_TYPES = (*INPUT_TYPES, "output")
TOTALS = ("input_processed", "output", "cost_usd")
DELTA, CUMULATIVE = "delta", "cumulative"
TEMPORALITY = {
    1: DELTA,
    2: CUMULATIVE,
    "AGGREGATION_TEMPORALITY_DELTA": DELTA,
    "AGGREGATION_TEMPORALITY_CUMULATIVE": CUMULATIVE,
}
# Attributes that identify a person, or already are part of the series key.
IGNORED = re.compile(r"(user|organization)\..*|session\.id|fsr\.run_id|type|model|query_source")
LABEL = re.compile(r"[A-Za-z0-9_.:\[\]-]{1,64}")

ARMS = ("N", "L0", "L1", "L2", "L3")
LANGUAGES = ("it", "en")
SEED = 20261228
RESAMPLES = 2000
TARGET = 0.20
MARGIN = 0.02
# Without any observed loss a bootstrap cannot show risk; rule of three: 3 / MARGIN.
MIN_FAMILIES_WITHOUT_LOSS = 150


def _documents(text):
    try:
        return [json.loads(text)]
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]


def _attributes(items):
    return {item["key"]: next(iter(item["value"].values()), None) for item in items or []}


def _label(value):
    return value if isinstance(value, str) and LABEL.fullmatch(value) else "unknown"


def _points(document):
    for resource in document.get("resourceMetrics", []):
        shared = _attributes(resource.get("resource", {}).get("attributes"))
        for scope in resource.get("scopeMetrics", []):
            for metric in scope.get("metrics", []):
                kind = METRICS.get(metric.get("name"))
                if not kind:
                    continue
                data = metric.get("sum", {})
                temporality = TEMPORALITY.get(data.get("aggregationTemporality"))
                for point in data.get("dataPoints", []):
                    yield kind, temporality, shared | _attributes(point.get("attributes")), point


def _number(point):
    try:
        value = float(point["asDouble"]) if "asDouble" in point else int(point["asInt"])
    except (KeyError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def _time(point, key):
    try:
        return int(point[key])
    except (KeyError, TypeError, ValueError):
        return None


def _total(temporality, samples):
    """samples maps (start, time) to value. Returns the counted total and the resets seen."""
    ordered = sorted(samples.items())
    if temporality == DELTA:
        return sum(value for _, value in ordered), 0
    total = resets = 0
    previous_start, previous = ordered[0][0][0], 0
    for (start, _), value in ordered:
        if start != previous_start or value < previous:
            total += previous
            resets += 1
        previous_start, previous = start, value
    return total + previous, resets


def _sum(values):
    values = list(values)
    return None if not values or any(v is None for v in values) else sum(values)


def _series_key(run, kind, attributes):
    """The counted field of a point and the identity of the series it belongs to."""
    field = attributes.get("type") if kind == "token" else "cost_usd"
    extra = tuple(sorted((k, str(v)) for k, v in attributes.items() if not IGNORED.fullmatch(k)))
    return field, (run, _label(attributes.get("query_source")),
                   _label(attributes.get("model")), field, attributes.get("session.id"), extra)


def _sample(kind, field, point):
    """(value, (start, time), problem) of one data point; problem is None when it is sound."""
    value = _number(point)
    when = (_time(point, "startTimeUnixNano"), _time(point, "timeUnixNano"))
    if kind == "token" and field not in TOKEN_TYPES:
        return value, when, "unknown_token_type"
    if value is None:
        return value, when, "invalid_value"
    return value, when, "invalid_time" if None in when else None


def _add_point(series, found, run, kind, temporality, attributes, point) -> int:
    """Record one point in its series and its problems in ``found``; 1 when it is a duplicate."""
    field, key = _series_key(run, kind, attributes)
    value, when, problem = _sample(kind, field, point)
    if problem:
        found.add(problem)
    if temporality is None:
        found.add("unknown_temporality")
    declared, samples = series.setdefault(key, (temporality, {}))
    if declared != temporality:
        found.add("mixed_temporality")
    if value is None or None in when:
        return 0
    if when not in samples:
        samples[when] = value
        return 0
    if samples[when] == value:
        return 1
    found.add("conflicting_duplicate")
    return 0


def _read_series(texts):
    """(series, problems per run, duplicates per run, whether a point names no run)."""
    series, errors, duplicates, unattributed = {}, {}, {}, False
    for document in (d for text in texts for d in _documents(text)):
        for kind, temporality, attributes, point in _points(document):
            run = attributes.get("fsr.run_id") or attributes.get("session.id")
            if not run:
                unattributed = True
                continue
            found = errors.setdefault(run, set())
            duplicates[run] = duplicates.get(run, 0) + _add_point(
                series, found, run, kind, temporality, attributes, point
            )
    return series, errors, duplicates, unattributed


def _count(series, runs):
    """Totals per run, origin, model and field, plus the counter resets seen per run."""
    counted, resets = {}, dict.fromkeys(runs, 0)
    for (run, source, model, field, *_), (temporality, samples) in series.items():
        models = counted.setdefault(run, {}).setdefault(source, {})
        fields = models.setdefault(model, {})
        if samples:
            total, seen = _total(temporality, samples)
            fields[field] = fields.get(field, 0) + total
            resets[run] += seen
    return counted, resets


def parse_telemetry(*texts):
    """Return one record per run: fsr.run_id when the operator set it, else session.id."""
    series, errors, duplicates, unattributed = _read_series(texts)
    counted, resets = _count(series, errors)
    runs = {}
    for run, found in errors.items():
        if unattributed:
            found.add("unattributed_points")
        runs[run] = _run(counted.get(run, {}), sorted(found))
        runs[run] |= {"duplicates": duplicates[run], "resets": resets[run]}
    return runs


def _run(sources, errors):
    reasons, origins = list(errors), {}
    for source, models in sorted(sources.items()):
        detail = {}
        for model, fields in sorted(models.items()):
            record = {name: fields.get(name) for name in (*TOKEN_TYPES, "cost_usd")}
            reasons += [f"missing:{source}/{model}/{n}" for n, v in record.items() if v is None]
            record["input_processed"] = _sum(record[name] for name in INPUT_TYPES)
            detail[model] = record
        origins[source] = {"models": detail} | {
            name: None if errors else _sum(m[name] for m in detail.values()) for name in TOTALS
        }
    if "main" not in origins:
        reasons.append("missing:main")
    totals = {
        name: _sum(o[name] for o in origins.values()) if "main" in origins else None
        for name in TOTALS
    }
    return totals | {"origins": origins, "reasons": reasons}


def _quantile(values, fraction):
    return sorted(values)[math.ceil(fraction * len(values)) - 1]


def _resample(clusters, statistic):
    """Sorted-ready bootstrap replicates, resampling whole families with a fixed seed."""
    rng = random.Random(SEED)
    size = len(clusters)
    return [statistic([clusters[rng.randrange(size)] for _ in range(size)])
            for _ in range(RESAMPLES)]


def _usable(observation, runs, uses):
    run = runs.get(observation.get("run_id"))
    if (run is None or uses[observation.get("run_id")] != 1
            or observation.get("telemetry_complete") is not True
            or type(observation.get("success")) is not bool):
        return None
    return run


def _pairs(cells, first, second, value):
    """Pairs of usable runs per (task, repetition), with the number of broken ones."""
    pairs, invalid = [], 0
    for arms in cells.values():
        left, right = arms.get(first, []), arms.get(second, [])
        values = [value(*item[0]) for item in (left, right) if len(item) == 1 and item[0][1]]
        if len(values) != 2 or None in values:
            invalid += 1
        else:
            pairs.append((left[0][0]["family"], *values))
    return pairs, invalid


def _families(pairs):
    grouped = {}
    for family, first, second in pairs:
        grouped.setdefault(family, []).append((first, second))
    return [grouped[family] for family in sorted(grouped)]


def _main_input(_, run):
    return run.get("origins", {}).get("main", {}).get("input_processed")


def _difference(cells, first, second):
    pairs, invalid = _pairs(cells, first, second, _main_input)
    mean = sum(a - b for _, a, b in pairs) / len(pairs) if pairs else None
    return {"mean": mean, "pairs": len(pairs), "invalid_pairs": invalid}


def _benefit(cells):
    def ratio(clusters):
        items = [pair for cluster in clusters for pair in cluster]
        native = sum(n for _, n in items)
        return 1 - sum(l3 for l3, _ in items) / native if native else None

    pairs, invalid = _pairs(cells, "L3", "N", lambda _, run: run.get("input_processed"))
    clusters = _families(pairs)
    value = ratio(clusters) if clusters else None
    interval = None
    if value is not None and len(clusters) > 1:
        replicates = [r for r in _resample(clusters, ratio) if r is not None]
        interval = [_quantile(replicates, 0.025), _quantile(replicates, 0.975)]
    return {"value": value, "ci95": interval, "pairs": len(pairs), "invalid_pairs": invalid}


def _quality(cells):
    def delta(clusters):
        items = [pair for cluster in clusters for pair in cluster]
        return sum(l3 - n for l3, n in items) / len(items)

    pairs, _ = _pairs(cells, "L3", "N", lambda observation, _: int(observation["success"]))
    clusters = _families(pairs)
    if not clusters:
        return {"delta": None, "lower95": None, "families": 0, "status": "indeterminata"}
    lower = _quantile(_resample(clusters, delta), 0.05)
    loss = any(l3 < n for _, l3, n in pairs)
    if lower <= -MARGIN:
        status = "non_accettata"
    elif not loss and len(clusters) < MIN_FAMILIES_WITHOUT_LOSS:
        status = "indeterminata"
    else:
        status = "accettata"
    return {"delta": delta(clusters), "lower95": lower, "families": len(clusters),
            "status": status}


def _verdict(benefit, quality):
    if benefit["invalid_pairs"] or benefit["ci95"] is None:
        return "indeterminato"
    if benefit["ci95"][0] < TARGET - 1e-12 or quality["status"] == "non_accettata":
        return "non_soddisfatto"
    return "soddisfatto" if quality["status"] == "accettata" else "indeterminato"


def _arm(observations):
    successes = sum(o["success"] for o, run in observations if run)
    cost = _sum(run.get("cost_usd") if run else None for _, run in observations)
    return {"runs": len(observations), "successes": successes,
            "cost_per_success": cost / successes if cost is not None and successes else None}


def balance(observations, runs):
    """Paired effects, cost per success and the 20% verdict, separately for each language."""
    uses = {}
    for observation in observations:
        uses[observation.get("run_id")] = uses.get(observation.get("run_id"), 0) + 1
    languages = {}
    for language in LANGUAGES:
        cells, arms = {}, {}
        for observation in observations:
            if observation["language"] != language:
                continue
            item = (observation, _usable(observation, runs, uses))
            cell = cells.setdefault((observation["task"], observation["repetition"]), {})
            cell.setdefault(observation["arm"], []).append(item)
            arms.setdefault(observation["arm"], []).append(item)
        benefit, quality = _benefit(cells), _quality(cells)
        languages[language] = {
            "listing_effect": _difference(cells, "L0", "L1"),
            "reinjection": _difference(cells, "L3", "L1"),
            "net_same_install": _difference(cells, "L0", "L3"),
            "product_benefit": benefit,
            "quality": quality,
            "arms": {name: _arm(arms[name]) for name in ARMS if name in arms},
            "verdict": _verdict(benefit, quality),
        }
    verdicts = {result["verdict"] for result in languages.values()}
    for overall in ("non_soddisfatto", "indeterminato", "soddisfatto"):
        if overall in verdicts:
            return {"languages": languages, "verdict": overall}
