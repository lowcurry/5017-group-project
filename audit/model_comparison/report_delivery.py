"""Recompute the fixed-query baseline and alternate decision rule offline."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from beehears_transport_retest import archive_rows
from current_results import GPT, QWEN, RERUN, SUPPLEMENTS, selected_cohorts
from curve_audit.current_study import template_report
from run import HOLDOUT, ROOT, WINDOWS, csv_rows, dump, file_digest, inputs, load
from score import score_run

ORIGINAL = Path(__file__).resolve().parent / "results"
DEEPSEEK = "deepseek-flash"
MAX = "qwen3.8-max"


def verify_manifests(directories):
    for folder in directories:
        manifest = load(folder / "manifest.json")
        for path, checksum in manifest["files"].items():
            if file_digest(ROOT / path) != checksum:
                raise ValueError(f"{folder.name}: changed frozen input {path}")


def paired_qwen(original):
    models = {model: {(r["window"], r["run_id"]): r for r in original if r["model"] == model}
              for model in (QWEN, MAX)}
    decisions = {model: {(r["window"], r["case_id"]): r for r in csv_rows(ORIGINAL / "decisions.csv")
                         if r["model"] == model and r["path"] == "recovery"}
                 for model in models}
    if decisions[QWEN].keys() != decisions[MAX].keys():
        raise ValueError("Original Qwen decision schedules differ")
    counts = Counter()
    for case, flash in decisions[QWEN].items():
        max_row = decisions[MAX][case]
        key = flash["window"], flash["run_id"]
        submitted = all(rows[key]["status"] == "completed" for rows in models.values())
        if flash["outcome"] == "deferred":
            reason = models[QWEN][key]["error"] or ""
            counts["flash_referrals_after_budget_stop" if "BudgetExceeded" in reason
                   else "flash_referrals_after_submission"] += 1
        if submitted:
            counts["both_submitted"] += 1
            counts["flash_correct"] += flash["outcome"] == "correct"
            counts["max_correct"] += max_row["outcome"] == "correct"
    return dict(counts)



def peak_delivery(decisions, quote):
    peak, = (d for d in decisions if d["rule"] == "peak_follow_up_hour" and d["path"] == "recovery")
    has_peak = peak["action"] is not None
    has_quote = quote["released"]
    joint_automatic = has_peak and has_quote
    joint_correct = joint_automatic and peak["outcome"] == "correct" and quote["raw_state"] == "correct"
    return {
        "scheduled_peak_decisions": 1,
        "correct_peak_and_quote": int(joint_correct),
        "automatic_errors": int(joint_automatic and not joint_correct),
        "additional_referrals": int(has_peak and not has_quote),
    }


def build(output):
    verify_manifests((ORIGINAL, RERUN / QWEN, RERUN / GPT, *SUPPLEMENTS))
    contexts = {window: inputs(window) for window in WINDOWS}
    reviewed = {window: {r["case_id"]: r for r in csv_rows(HOLDOUT / window / "decisions.csv")}
                for window in WINDOWS}
    schedule = {(window, spec["run_id"]): spec for window, ctx in contexts.items() for spec in ctx[-1]}
    original = archive_rows(ORIGINAL)
    latest, _ = selected_cohorts()
    models = {model: {(r["window"], r["run_id"]): r for r in original if r["model"] == model}
              for model in (DEEPSEEK, MAX)} | latest
    for model, rows in models.items():
        if rows.keys() != schedule.keys() or any(
            row["model"] != model or row["origin"] != "live"
            or any(row[field] != value for field, value in schedule[key].items())
            for key, row in rows.items()
        ):
            raise ValueError(f"Capture does not match the complete report schedule: {model}")
    template = Counter()
    template_by_rule = Counter()
    template_peak = Counter()
    for key, spec in schedule.items():
        window, _ = key
        context = contexts[window]
        primary, _, tasks, _, _ = context
        report, _ = template_report(primary, tasks[spec["task_id"]])
        raw, published, decisions, quote = score_run(
            {**spec, "window": window, "model": "fixed-template", "report": report}, context, reviewed[window])
        template["correct_and_reproducible"] += raw["reproducible_correct"]
        if spec["task_id"] == "H02":
            template_peak.update(peak_delivery(decisions, quote))
        template["answerable_claims"] += raw["answerable"]
        template["correctly_published"] += published["recovery"]["correct"]
        for decision in decisions:
            if decision["path"] == "recovery":
                template[decision["outcome"]] += 1
                template["scheduled_decisions"] += 1
                if decision["outcome"] == "correct":
                    template_by_rule[decision["rule"]] += 1

    delivery = {}
    for model, rows in models.items():
        counts = Counter()
        for key, row in rows.items():
            if row["task_id"] != "H02":
                continue
            window, _ = key
            _, _, decisions, quote = score_run(row, contexts[window], reviewed[window])
            counts.update(peak_delivery(decisions, quote))
        delivery[model] = dict(counts)
    dump(output, {
        "template": {**dict(template), "correct_by_rule": dict(template_by_rule), "peak_and_quote": dict(template_peak)},
        "matched_qwen_48k": paired_qwen(original),
        "delivery": delivery,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args().output)
