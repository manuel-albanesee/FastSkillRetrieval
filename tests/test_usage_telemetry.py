"""Offline telemetry adapter and arm balance. All data here is synthetic."""

import importlib.util
import json
import random
from pathlib import Path

import pytest

from fastskillretrieval.usage_telemetry import balance, parse_telemetry

ROOT = Path(__file__).parents[1]
TYPES = ("input", "cacheRead", "cacheCreation", "output")


def point(value, time=10, start=1, **attributes):
    extra = {key.replace("__", "."): text for key, text in attributes.items()}
    attributes = {"session.id": "s1", "model": "m", "query_source": "main"} | extra
    return {
        "attributes": [
            {"key": key, "value": {"stringValue": text}}
            for key, text in attributes.items()
            if text is not None
        ],
        "startTimeUnixNano": str(start),
        "timeUnixNano": str(time),
        "asInt" if isinstance(value, int) else "asDouble": value,
    }


def export(tokens=(), cost=(), temporality=1, resource=()):
    metrics = [
        {
            "name": f"claude_code.{name}.usage",
            "sum": {"aggregationTemporality": temporality, "dataPoints": list(points)},
        }
        for name, points in (("token", tokens), ("cost", cost))
    ]
    attributes = [{"key": k, "value": {"stringValue": v}} for k, v in resource]
    return {
        "resourceMetrics": [
            {"resource": {"attributes": attributes}, "scopeMetrics": [{"metrics": metrics}]}
        ]
    }


def request(values=(100, 800, 50, 7), cost=0.5, **attributes):
    tokens = [point(v, type=t, **attributes) for t, v in zip(TYPES, values, strict=True)]
    return tokens, [point(cost, **attributes)]


def document(*requests, **kwargs):
    return export(
        [p for tokens, _ in requests for p in tokens],
        [p for _, cost in requests for p in cost],
        **kwargs,
    )


def only_run(*documents):
    runs = parse_telemetry("\n".join(json.dumps(d) for d in documents))
    assert list(runs) == ["s1"]
    return runs["s1"]


# AC-01
def test_input_is_input_plus_both_cache_fields_and_output_and_cost_stay_apart():
    run = only_run(document(request()))
    assert (run["input_processed"], run["output"], run["cost_usd"]) == (950, 7, 0.5)
    assert run["origins"]["main"]["models"]["m"]["cacheRead"] == 800
    assert run["reasons"] == []


def test_origins_and_models_are_separate_and_unknown_origin_stays_unknown():
    run = only_run(
        document(
            request(),
            request((1, 2, 3, 4), 0.25, query_source="subagent", model="small"),
            request((1, 0, 0, 1), 0.0, query_source="auxiliary"),
            request((2, 0, 0, 1), 0.0, query_source="something_new"),
        )
    )
    assert {name: o["input_processed"] for name, o in run["origins"].items()} == {
        "main": 950,
        "subagent": 6,
        "auxiliary": 1,
        "something_new": 2,
    }
    assert run["input_processed"] == 959
    assert run["cost_usd"] == 0.75


# AC-02
def test_delta_points_add_up_and_a_late_background_request_is_included():
    late = request((5, 0, 0, 1), 0.25, query_source="auxiliary")
    for item in late[0] + late[1]:
        item["timeUnixNano"] = "999"
    run = only_run(document(request()), document(request(), late))
    assert run["origins"]["main"]["input_processed"] == 950
    assert run["duplicates"] == 5
    assert run["origins"]["auxiliary"]["input_processed"] == 5


def test_distinct_delta_intervals_are_summed():
    tokens = [point(v, time=t, type="input") for t, v in ((10, 3), (20, 4))]
    run = only_run(export(tokens))
    assert run["origins"]["main"]["models"]["m"]["input"] == 7


def test_cumulative_samples_are_never_added_together():
    tokens = [point(v, time=t, type="input") for t, v in ((30, 9), (10, 3), (20, 5))]
    run = only_run(export(tokens, temporality=2))
    assert run["origins"]["main"]["models"]["m"]["input"] == 9
    assert run["resets"] == 0


@pytest.mark.parametrize("second_start", [1, 25])
def test_counter_reset_starts_a_new_segment(second_start):
    tokens = [
        point(10, time=10, type="input"),
        point(12, time=20, type="input"),
        point(4, time=30, start=second_start, type="input"),
        point(6, time=40, start=second_start, type="input"),
    ]
    run = only_run(export(tokens, temporality="AGGREGATION_TEMPORALITY_CUMULATIVE"))
    assert run["origins"]["main"]["models"]["m"]["input"] == 18
    assert run["resets"] == 1


def test_a_zero_first_sample_and_a_flat_counter_are_not_resets():
    tokens = [point(v, time=t, type="input") for t, v in ((10, 0), (20, 4), (30, 4))]
    run = only_run(export(tokens, temporality=2))
    assert (run["origins"]["main"]["models"]["m"]["input"], run["resets"]) == (4, 0)
    assert only_run(document(request()))["resets"] == 0


def test_a_new_start_time_is_a_reset_even_when_the_value_grew():
    tokens = [point(3, time=10, type="input"), point(8, time=30, start=20, type="input")]
    run = only_run(export(tokens, temporality=2))
    assert run["origins"]["main"]["models"]["m"]["input"] == 11


def test_series_that_differ_only_by_an_extra_attribute_are_both_counted():
    tokens = [point(3, type="input", effort="low"), point(3, type="input", effort="high")]
    run = only_run(export(tokens, temporality=2))
    assert run["origins"]["main"]["models"]["m"]["input"] == 6
    assert run["duplicates"] == 0


# AC-03
@pytest.mark.parametrize("missing", ["input", "cacheRead", "cacheCreation"])
def test_missing_input_field_is_null_with_reason_not_zero(missing):
    tokens, cost = request()
    tokens = [p for p in tokens if {"key": "type", "value": {"stringValue": missing}}
              not in p["attributes"]]
    run = only_run(export(tokens, cost))
    assert run["input_processed"] is None
    assert run["origins"]["main"]["input_processed"] is None
    assert run["reasons"] == [f"missing:main/m/{missing}"]
    assert (run["output"], run["cost_usd"]) == (7, 0.5)


def test_missing_output_or_cost_only_nulls_that_total():
    tokens, _ = request()
    run = only_run(export([p for p in tokens[:3]]))
    assert (run["input_processed"], run["output"], run["cost_usd"]) == (950, None, None)
    assert run["reasons"] == ["missing:main/m/output", "missing:main/m/cost_usd"]


def test_a_run_without_main_requests_has_no_total():
    run = only_run(document(request(query_source="subagent")))
    assert run["input_processed"] is None
    assert "missing:main" in run["reasons"]


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"asInt": -1}, "invalid_value"),
        ({"asInt": "x"}, "invalid_value"),
        ({"asInt": None}, "invalid_value"),
        ({"timeUnixNano": None}, "invalid_time"),
    ],
)
def test_a_broken_point_makes_the_whole_run_indeterminate(change, reason):
    tokens, cost = request()
    tokens[0] = tokens[0] | change
    run = only_run(export(tokens, cost))
    assert (run["input_processed"], run["output"], run["cost_usd"]) == (None, None, None)
    assert run["origins"]["main"]["input_processed"] is None
    assert reason in run["reasons"]


def test_conflicting_duplicate_mixed_or_unknown_temporality_and_unknown_type():
    tokens = [point(1, type="input"), point(2, type="input")]
    assert "conflicting_duplicate" in only_run(export(tokens))["reasons"]
    assert "unknown_temporality" in only_run(document(request(), temporality=0))["reasons"]
    later = [point(1, time=99, type="input")]
    mixed = only_run(document(request()), export(later, temporality=2))
    assert "mixed_temporality" in mixed["reasons"]
    odd = only_run(document(request()), export([point(5, type="cacheCreation1h")]))
    assert "unknown_token_type" in odd["reasons"]
    assert odd["input_processed"] is None


def test_a_point_without_a_run_makes_every_run_indeterminate():
    orphan = export([point(1, type="input", session__id=None)])
    run = only_run(document(request()), orphan)
    assert run["input_processed"] is None
    assert "unattributed_points" in run["reasons"]


def test_run_id_resource_attribute_wins_over_session_id():
    runs = parse_telemetry(json.dumps(document(request(), resource=[("fsr.run_id", "r7")])))
    assert list(runs) == ["r7"]


# AC-04
def test_result_usage_tool_totals_and_other_signals_are_ignored():
    noise = [
        {"type": "result", "usage": {"input_tokens": 5000}, "total_cost_usd": 9},
        {"hook_event_name": "PostToolUse", "tool_response": {"totalTokens": 4000}},
        {"resourceLogs": []},
        {"resourceMetrics": [{"scopeMetrics": [{"metrics": [
            {"name": "claude_code.session.count", "sum": {"dataPoints": [point(1)]}}]}]}]},
    ]
    assert only_run(document(request()), *noise) == only_run(document(request()))


def test_identity_attributes_and_prompts_never_reach_the_result():
    secret = {"user__email": "a@example.test", "user__account_uuid": "acc-1",
              "user__id": "u-1", "organization__id": "org-1", "prompt": "secret prompt"}
    result = parse_telemetry(json.dumps(document(request(**secret),
                                                 resource=[("user.email", "b@example.test")])))
    text = json.dumps(result)
    for value in (*secret.values(), "b@example.test"):
        assert value not in text


def test_free_text_in_model_or_origin_is_not_kept():
    run = only_run(document(request(model="please summarise my file", query_source=None)))
    assert list(run["origins"]) == ["unknown"]
    assert list(run["origins"]["unknown"]["models"]) == ["unknown"]


def test_several_exports_are_read_as_one_study():
    text = json.dumps(document(request()), indent=2)
    run = parse_telemetry(text, text)["s1"]
    assert (run["input_processed"], run["duplicates"]) == (950, 5)


def test_a_truncated_export_is_an_error():
    with pytest.raises(ValueError):
        parse_telemetry(json.dumps(document(request()))[:-3])


# Balance. Input processed per arm, synthetic.
ARMS = {"N": 1000, "L0": 1010, "L1": 910, "L2": 1100, "L3": 700}


def study(families=4, languages=("it", "en"), arms=ARMS, repetitions=1, success=lambda *_: True):
    observations, runs = [], {}
    for language in languages:
        for family in range(families):
            for repetition in range(1, repetitions + 1):
                for arm, tokens in arms.items():
                    run_id = f"{language}-{family}-{repetition}-{arm}"
                    observations.append({
                        "task": f"t{family}", "family": f"f{family}", "language": language,
                        "arm": arm, "repetition": repetition, "run_id": run_id,
                        "success": success(language, family, arm), "telemetry_complete": True,
                    })
                    runs[run_id] = {
                        "input_processed": tokens,
                        "cost_usd": tokens / 1000,
                        "origins": {"main": {"input_processed": tokens - 100}},
                        "reasons": [],
                    }
    return observations, runs


# AC-05
def test_effects_keep_their_sign_and_benefit_is_one_minus_the_ratio_of_sums():
    result = balance(*study())["languages"]["it"]
    assert result["listing_effect"] == {"mean": 100, "pairs": 4, "invalid_pairs": 0}
    assert result["reinjection"]["mean"] == -210
    assert result["net_same_install"]["mean"] == 310
    assert result["product_benefit"]["value"] == pytest.approx(0.3)
    assert result["product_benefit"]["ci95"] == pytest.approx([0.3, 0.3])
    assert result["arms"]["L3"] == {"runs": 4, "successes": 4,
                                    "cost_per_success": pytest.approx(0.7)}


def test_negative_saving_is_kept():
    result = balance(*study(arms={"N": 1000, "L3": 1500}))["languages"]["en"]
    assert result["product_benefit"]["value"] == pytest.approx(-0.5)
    assert result["verdict"] == "non_soddisfatto"
    assert result["listing_effect"] == {"mean": None, "pairs": 0, "invalid_pairs": 4}


def test_bootstrap_resamples_families_with_a_fixed_seed():
    observations, runs = study(families=6)
    for family in range(6):
        runs[f"it-{family}-1-L3"]["input_processed"] = 500 + family * 80
    first = balance(observations, runs)["languages"]["it"]["product_benefit"]
    assert first == balance(observations, runs)["languages"]["it"]["product_benefit"]
    low, high = first["ci95"]
    assert low < first["value"] < high


def test_interval_is_the_nearest_rank_of_seeded_family_resamples():
    observations, runs = study(families=7)
    values = [500, 530, 610, 640, 790, 805, 990]
    for family, tokens in enumerate(values):
        runs[f"it-{family}-1-L3"]["input_processed"] = tokens
    rng = random.Random(20261228)
    draws = sorted(1 - sum(values[rng.randrange(7)] for _ in range(7)) / 7000
                   for _ in range(2000))
    ci = balance(observations, runs)["languages"]["it"]["product_benefit"]["ci95"]
    assert ci == pytest.approx([draws[49], draws[1949]], abs=1e-12)


def test_one_family_gives_no_interval_and_no_pairs_give_no_quality():
    one = balance(*study(families=1, repetitions=3))["languages"]["it"]
    assert (one["product_benefit"]["ci95"], one["verdict"]) == (None, "indeterminato")
    two = balance(*study(families=2))["languages"]["it"]
    assert two["product_benefit"]["ci95"] is not None
    none = balance(*study(arms={"L0": 5}))["languages"]["it"]["quality"]
    assert none == {"delta": None, "lower95": None, "families": 0, "status": "indeterminata"}


def test_a_lower_bound_on_the_margin_itself_is_not_accepted():
    observations, runs = study(families=3, repetitions=50)
    for observation in observations:
        observation["success"] = not (observation["arm"] == "L3"
                                      and observation["repetition"] == 1)
    quality = balance(observations, runs)["languages"]["it"]["quality"]
    assert (quality["lower95"], quality["status"]) == (-0.02, "non_accettata")


def test_an_interval_that_straddles_twenty_percent_is_not_satisfied():
    observations, runs = study(families=150)
    for language in ("it", "en"):
        for family in range(150):
            runs[f"{language}-{family}-1-L3"]["input_processed"] = 500 if family % 2 else 1100
    result = balance(observations, runs)
    low, high = result["languages"]["it"]["product_benefit"]["ci95"]
    assert low < 0.2 < high
    assert result["verdict"] == "non_soddisfatto"


# AC-06
def broken(change):
    observations, runs = study()
    change(observations, runs)
    return balance(observations, runs)["languages"]["it"]


@pytest.mark.parametrize(
    "change",
    [
        lambda o, r: o.pop(next(i for i, x in enumerate(o) if x["arm"] == "L3")),
        lambda o, r: o.append(next(x for x in o if x["arm"] == "L3")),
        lambda o, r: r.pop("it-0-1-L3"),
        lambda o, r: r["it-0-1-L3"].update(input_processed=None),
        lambda o, r: next(x for x in o if x["run_id"] == "it-0-1-L3").update(
            telemetry_complete=False),
        lambda o, r: next(x for x in o if x["run_id"] == "it-0-1-L3").pop("success"),
    ],
    ids=["no-arm", "duplicate", "no-run", "null-tokens", "not-flushed", "no-success"],
)
def test_a_broken_pair_is_dropped_not_imputed_and_blocks_the_verdict(change):
    result = broken(change)
    benefit = result["product_benefit"]
    assert (benefit["pairs"], benefit["invalid_pairs"]) == (3, 1)
    assert benefit["value"] == pytest.approx(0.3)
    assert result["verdict"] == "indeterminato"


def test_one_run_cannot_serve_two_observations():
    result = broken(lambda o, r: next(x for x in o if x["run_id"] == "it-1-1-L3").update(
        run_id="it-0-1-L3"))
    assert result["product_benefit"]["invalid_pairs"] == 2


def test_cost_per_success_is_null_without_all_costs_or_successes():
    result = broken(lambda o, r: r["it-0-1-L3"].update(cost_usd=None))
    assert result["arms"]["L3"]["cost_per_success"] is None
    failed = balance(*study(success=lambda *_: False))["languages"]["it"]
    assert failed["arms"]["N"] == {"runs": 4, "successes": 0, "cost_per_success": None}


# AC-07
def test_verdict_needs_the_lower_bound_and_accepted_quality():
    result = balance(*study(families=150))
    assert result["languages"]["it"]["quality"]["status"] == "accettata"
    assert result["verdict"] == "soddisfatto"


def test_a_small_study_without_losses_cannot_accept_quality():
    result = balance(*study(families=149))
    assert result["languages"]["it"]["quality"]["status"] == "indeterminata"
    assert result["verdict"] == "indeterminato"


def test_success_loss_beyond_the_margin_rejects_quality():
    lost = lambda language, family, arm: not (arm == "L3" and family < 20)  # noqa: E731
    quality = balance(*study(families=200, success=lost))["languages"]["it"]["quality"]
    assert quality["delta"] == pytest.approx(-0.1)
    assert quality["lower95"] < -0.1 + 0.001
    assert quality["status"] == "non_accettata"


def test_a_tiny_loss_within_the_margin_is_accepted():
    lost = lambda language, family, arm: not (arm == "L3" and family == 0)  # noqa: E731
    result = balance(*study(families=400, success=lost))["languages"]["it"]
    assert -0.02 < result["quality"]["lower95"] < 0
    assert result["quality"]["status"] == "accettata"


def test_benefit_below_twenty_percent_is_not_satisfied_even_without_quality_evidence():
    result = balance(*study(arms={"N": 1000, "L3": 801}))
    assert result["verdict"] == "non_soddisfatto"
    assert result["languages"]["it"]["verdict"] == "non_soddisfatto"


def test_exactly_twenty_percent_counts():
    result = balance(*study(families=150, arms={"N": 1000, "L3": 800}))
    assert result["verdict"] == "soddisfatto"


def test_a_missing_language_leaves_the_verdict_open():
    result = balance(*study(families=150, languages=("it",)))
    assert result["languages"]["it"]["verdict"] == "soddisfatto"
    assert result["languages"]["en"]["verdict"] == "indeterminato"
    assert result["verdict"] == "indeterminato"


# AC-08
def test_report_script_joins_telemetry_and_observations(tmp_path, capsys):
    spec = importlib.util.spec_from_file_location("usage_report",
                                                  ROOT / "scripts" / "usage_report.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    telemetry = tmp_path / "metrics.jsonl"
    telemetry.write_text(json.dumps(document(request())) + "\n", encoding="utf-8")
    observations = tmp_path / "observations.json"
    observations.write_text(json.dumps({"observations": [
        {"task": "t", "family": "f", "language": "it", "arm": "N", "repetition": 1,
         "run_id": "s1", "success": True, "telemetry_complete": True}]}), encoding="utf-8")
    assert script.main(["--telemetry", str(telemetry), "--observations", str(observations)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["runs"]["s1"]["input_processed"] == 950
    assert report["balance"]["languages"]["it"]["arms"]["N"]["runs"] == 1
    assert report["balance"]["verdict"] == "indeterminato"
    assert list(report) == sorted(report)
    for argv in (["--telemetry", str(telemetry)], ["--observations", str(observations)]):
        with pytest.raises(SystemExit):
            script.main(argv)
