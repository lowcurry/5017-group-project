"""Build the reader-first MSBD5017 report from public repository archives."""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from reportlab.graphics import renderSVG
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.platypus import Flowable, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

A4_W, A4_H = A4
MARGIN = 50
WIDTH = A4_W - 2 * MARGIN
NAVY = colors.HexColor("#1E242B")
TEAL = colors.HexColor("#1B365D")
SLATE = colors.HexColor("#5A6577")
PALE = colors.HexColor("#F6F7F9")
ALT = colors.HexColor("#FFFFFF")
LINE = colors.HexColor("#CBD2D9")
SUBTLE = colors.HexColor("#E5E9EF")
WHITE = colors.white
TITLE = "An Auditable Investigation Agent for Curve 3pool"
AUTHORS = "HE Yuequn, WANG Hanyang, WU Yuxuan"
WINDOWS = ("2023-06-15", "2023-10-23", "2024-01-11")
HOLDOUT = Path("audit/holdout_validation")
RECOVERY = Path("audit/evidence_recovery/results")
FORMAL = Path("baseline/experiments/formal_v1/result_summary.json")
POLICIES = Path("decision_cost/results/policy-summary.csv")
HISTORICAL = Path("baseline/audit/decision_replay_20261112/results.json")
MODEL_AUDIT = Path("audit/model_comparison")
MODEL_NAMES = {
    "deepseek-flash": "DeepSeek V4.1 Flash",
    "qwen3.8-flash": "Qwen 3.8 Flash",
    "qwen3.8-max": "Qwen 3.8 Max",
    "gpt-6.2-sol": "GPT-6.2 Sol",
}


def style(name, size, lead, color=NAVY, font="Times-Roman", after=6, before=0):
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=lead,
                          textColor=color, spaceAfter=after, spaceBefore=before)


STYLES = {
    "kicker": style("kicker", 8.8, 12, TEAL, "Helvetica-Bold", after=6),
    "title": style("title", 23.5, 28, NAVY, "Helvetica-Bold", after=8),
    "h1": style("h1", 19.5, 24, NAVY, "Helvetica-Bold", after=10),
    "h2": style("h2", 11.8, 15.5, TEAL, "Helvetica-Bold", before=9, after=5),
    "body": style("body", 10.4, 14.8, NAVY, "Times-Roman", after=6),
    "item": ParagraphStyle("item", fontName="Times-Roman", fontSize=10.4, leading=14.8, textColor=NAVY, leftIndent=16, firstLineIndent=-12, spaceAfter=5),
    "lead": style("lead", 11.3, 16.0, NAVY, "Times-Roman", after=9),
    "small": style("small", 9.1, 12.8, SLATE, "Times-Roman", after=5),
    "caption": style("caption", 8.8, 12.4, SLATE, "Times-Roman", after=9),
    "cell": style("cell", 9.2, 12.6, NAVY, "Times-Roman", after=0),
    "head": style("head", 8.9, 11.8, TEAL, "Helvetica-Bold", after=0),
    "code": style("code", 8.2, 11.8, SLATE, "Courier"),
    "card": style("card", 9.9, 14.0, NAVY, "Times-Roman", after=0),
}


def read_json(root, path):
    return json.loads((root / path).read_text(encoding="utf-8"))


def read_rows(root, path):
    with (root / path).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def elapsed(seconds):
    mins, secs = divmod(int(seconds), 60)
    return f"{mins} min {secs:02d} s"


def pair(a, b):
    return f"{a} -> {b}"


class Workflow(Flowable):
    """Draw a static vector flowchart with a separate evidence recovery branch."""

    def __init__(self):
        super().__init__()
        self.width = WIDTH
        self.height = 320

    def draw(self):
        c = self.canv
        center, left, right = WIDTH / 2, 119, WIDTH - 119
        self._arrow(c, center, 278, center, 262)
        c.setStrokeColor(TEAL)
        c.line(center, 224, center, 214)
        c.line(left, 214, right, 214)
        self._arrow(c, left, 214, left, 203)
        self._arrow(c, right, 214, right, 203)
        c.line(left, 165, left, 154)
        c.line(right, 165, right, 154)
        c.line(left, 154, right, 154)
        self._arrow(c, center, 154, center, 143)
        self._arrow(c, center, 101, center, 85)
        self._arrow(c, center, 49, center, 35)
        self._node(c, center - 151, 278, 302, 34, "1  Record observations at fixed blocks",
                   "Store block IDs, token balances and size-specific quotes")
        self._node(c, center - 151, 224, 302, 38, "2  Generate candidate claims",
                   "Record query, result, unit, evidence IDs, data hash and formula version")
        self._node(c, 9, 165, 220, 38, "3A  Verification only",
                   "Send the original claims to the publication checks")
        self._node(c, WIDTH - 229, 165, 220, 38, "3B  Citation recovery",
                   "Recompute from the primary archive and add eligible IDs", accented=True)
        self._node(c, center - 151, 101, 302, 42, "4  Apply common publication checks",
                   "Check both sources, covered arithmetic and claim dependencies")
        self._node(c, center - 151, 49, 302, 36, "5  Publish claims that pass",
                   "Build the published answer from retained structured claims")
        self._node(c, center - 151, 0, 302, 35, "6  Apply the decision rule",
                   "Send the decision to a reviewer when a required claim is missing")

    @staticmethod
    def _node(c, x, y, w, h, header, sub, accented=False):
        c.setFillColor(PALE if accented else WHITE)
        c.setStrokeColor(TEAL if accented else LINE)
        c.setLineWidth(1.1 if accented else 0.75)
        c.roundRect(x, y, w, h, 3, stroke=1, fill=1)
        c.setFillColor(TEAL if accented else NAVY)
        c.setFont("Helvetica-Bold", 8.8)
        c.drawString(x + 9, y + h - 13, header)
        c.setFillColor(SLATE)
        c.setFont("Helvetica", 8.0)
        c.drawString(x + 9, y + h - 25, sub)

    @staticmethod
    def _arrow(c, x1, y1, x2, y2):
        c.setStrokeColor(TEAL)
        c.setLineWidth(1)
        c.line(x1, y1, x2, y2)
        if x1 == x2:
            c.line(x2, y2, x2 - 2.6, y2 + 4)
            c.line(x2, y2, x2 + 2.6, y2 + 4)
        else:
            direction = 4 if x2 < x1 else -4
            c.line(x2, y2, x2 + direction, y2 + 2.6)
            c.line(x2, y2, x2 + direction, y2 - 2.6)


def review_cost_figure(costs):
    figure = Drawing(WIDTH, 139)
    left, plot_width = 113, WIDTH - 181
    range_cny = 400

    def x(amount):
        return left + float(amount) * plot_width / range_cny

    regular_color = colors.HexColor("#7BA3B5")
    for value in range(0, range_cny + 1, 100):
        figure.add(Line(x(value), 35, x(value), 123, strokeColor=SUBTLE, strokeWidth=0.7))
        figure.add(String(x(value), 23, str(value), textAnchor="middle", fontSize=8, fillColor=SLATE))
    for index, (label, regular, with_quote) in enumerate(costs):
        y = 115 - index * 23
        figure.add(String(0, y - 4, label, fontSize=9, fillColor=NAVY))
        for bar_y, amount, color in ((y, regular, regular_color), (y - 8, with_quote, TEAL)):
            figure.add(Rect(left, bar_y, x(amount) - left, 6, fillColor=color, strokeColor=None))
            figure.add(String(x(amount) + 4, bar_y, f"{amount:.2f}", fontSize=7.5, fillColor=NAVY))
    figure.add(String(left + plot_width / 2, 12, "Estimated cost per 54 decisions (CNY)",
                      textAnchor="middle", fontSize=8, fillColor=SLATE))
    for legend_x, label, color in ((0, "Original rules", regular_color), (100, "Peak requires quote", TEAL)):
        figure.add(Rect(legend_x, 1, 7, 7, fillColor=color, strokeColor=None))
        figure.add(String(legend_x + 11, 1, label, fontSize=8, fillColor=SLATE))
    return figure


def build(root, output, edition, chart_output=None):
    formal = read_json(root, FORMAL)
    groups = formal["by_group"]
    policies = {r["policy"]: r for r in read_rows(root, POLICIES)}
    scenario = read_json(root, Path("decision_cost/scenario.json"))
    historical = read_json(root, HISTORICAL)["research"]["overall"]
    recovery = read_json(root, RECOVERY / "recovery_summary.json")
    recovered_formal = recovery["formal_36_runs"]["totals"]
    replay = recovery["decision_replay_36"]
    fault = recovery["fault_safety_gates"]
    alert = read_json(root, HOLDOUT / "alert-metrics.json")
    billing = read_json(root, HOLDOUT / "billing-reconciliation.json")
    human = read_json(root, HOLDOUT / "human-timing-observed.json")
    timing = read_json(root, HOLDOUT / "timing-summary.json")
    summaries = {day: read_json(root, HOLDOUT / day / "summary.json") for day in WINDOWS}
    n_cases = sum(x["arms"]["baseline"]["cases"] for x in summaries.values())
    arms = ("baseline", "recovery")
    totals = {a: {field: sum(x["arms"][a][field] for x in summaries.values())
                  for field in ("to_human", "published_correct_claims", "auto_error", "auto_completed")}
              for a in arms}
    refs = pair(*(totals[a]["to_human"] for a in arms))
    pubs = pair(*(totals[a]["published_correct_claims"] for a in arms))
    money_exact = f'{Decimal(billing["recorded_charge"]):.8f}'
    money_short = f'{Decimal(billing["recorded_charge"]):.2f}'
    recorded = human["observations"]
    original_models = read_json(root, MODEL_AUDIT / "results/summary.json")["models"]
    latest_models = read_json(root, MODEL_AUDIT / "current_results/summary.json")
    selected = {
        model: latest_models["models"][model] if model in latest_models["models"]
        else original_models[model]["recovery"]
        for model in MODEL_NAMES
    }
    gpt_billing = latest_models["gpt_billing"]
    gpt_costs = latest_models["gpt_replacement_cost_estimates_cny"]
    gpt_reasoning = latest_models["gpt_reasoning_token_telemetry"]
    (report_count, claim_count, decision_count), = {
        (row["scheduled_reports"], row["answerable_claims"], row["scheduled_decisions"])
        for row in selected.values()
    }
    hourly_cny = Decimal(latest_models["labor_hkd_per_hour"]) * Decimal(latest_models["cny_per_hkd"])
    mean_review_seconds = Decimal(latest_models["observed_mean_review_seconds"])
    cny_per_review = hourly_cny * mean_review_seconds / 3600
    all_review_cost = cny_per_review * decision_count
    delivery = read_json(root, Path("report/delivery-results.json"))
    template_delivery = delivery["template"]
    template_quote = template_delivery["peak_and_quote"]
    qwen_pair = delivery["matched_qwen_48k"]
    quote_delivery = delivery["delivery"]
    quote_referrals = {
        model: row["referrals"] + quote_delivery[model]["additional_referrals"]
        for model, row in selected.items()
    }
    model_costs = {
        model: (
            Decimal(gpt_costs["retained_report_api"] if model == "gpt-6.2-sol" else row["api_list_cny_known_usage"]),
            cny_per_review * row["referrals"],
        )
        for model, row in selected.items()
    }
    decision_rules = {
        "share_direction": "USDC share direction",
        "peak_follow_up_hour": "Peak follow-up hour",
        "concentration_alert": "Concentration alert",
    }
    outcomes = {model: {} for model in MODEL_NAMES}
    for archive, models in (("results/decisions.csv", original_models.keys() - latest_models["models"].keys()),
                            ("current_results/by-decision.csv", latest_models["models"].keys())):
        for row in read_rows(root, MODEL_AUDIT / archive):
            if row["model"] in models and row["path"] == "recovery":
                key = row["window"], row["case_id"]
                model_outcomes = outcomes[row["model"]]
                if key in model_outcomes:
                    raise ValueError(f"Duplicate model comparison case: {row['model']} {key}")
                model_outcomes[key] = row
    reference = outcomes["deepseek-flash"]
    for model, model_outcomes in outcomes.items():
        if model_outcomes.keys() != reference.keys() or any(
            (row["rule"], row["expected"]) != (reference[key]["rule"], reference[key]["expected"])
            for key, row in model_outcomes.items()
        ):
            raise ValueError(f"Mismatched reference decisions for {model}")
    rule_totals = Counter(row["rule"] for row in reference.values())
    if rule_totals.keys() != decision_rules.keys() or sum(rule_totals.values()) != decision_count:
        raise ValueError("Model comparison decision counts differ from the scheduled rules")
    automatic = {
        model: Counter(row["rule"] for row in model_outcomes.values() if row["outcome"] == "correct")
        for model, model_outcomes in outcomes.items()
    }
    if any(sum(automatic[model].values()) != row["correct_auto_decisions"] for model, row in selected.items()):
        raise ValueError("Reported automatic decisions differ from the paired archive")
    qwen_covered = Counter(
        row["rule"] for key, row in outcomes["qwen3.8-flash"].items()
        if row["outcome"] == "deferred" and outcomes["qwen3.8-max"][key]["outcome"] == "correct"
    )
    qwen_api_premium = model_costs["qwen3.8-max"][0] - model_costs["qwen3.8-flash"][0]
    qwen_break_even_review_cost = qwen_api_premium / sum(qwen_covered.values())
    minutes = elapsed(sum(x["seconds"] for x in recorded))
    timing_rows = list(timing["events"].values())
    t1, t2 = (f'{x["median_incremental_wall_ms"]:.2f}' for x in timing_rows)
    g, e = (f'{groups[k]["reproducible_correct"]}/{groups[k]["answerable"]}' for k in ("G", "E"))
    g_pct = 100 * groups["G"]["reproducible_correct"] / groups["G"]["answerable"]
    e_pct = 100 * groups["E"]["reproducible_correct"] / groups["E"]["answerable"]
    jdate = WINDOWS[0]
    example = next(r for r in read_json(root, HOLDOUT / jdate / "recovery-trace.json")
                   if r["run_id"] == "H02_G_1")
    peak = next(c for c in example["recovery_publication"]["claims"] if c["slot_id"] == "S2")
    quote = next(c for c in example["recovery_publication"]["claims"] if c["slot_id"] == "S3")
    recovered_ids = example["recovery_records"]["S2"]["recovered_evidence_ids"]
    peak_hour, quote_hour = (c["target_timestamp_utc"][11:16] for c in (peak, quote))
    flow = []

    def p(content, kind="body"):
        flow.append(Paragraph(content, STYLES[kind]))

    def section(kicker, title):
        p(kicker, "kicker")
        p(title, "h1")

    def table(headers, rows, widths):
        values = [[Paragraph(x, STYLES["head"]) for x in headers]]
        values.extend([Paragraph(str(x), STYLES["cell"]) for x in row] for row in rows)
        t = Table(values, colWidths=widths, repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), PALE),
            ("LINEABOVE", (0, 0), (-1, 0), 1.1, TEAL),
            ("LINEBELOW", (0, 0), (-1, 0), 0.7, TEAL),
            ("LINEBELOW", (0, 1), (-1, -2), 0.35, SUBTLE),
            ("LINEBELOW", (0, -1), (-1, -1), 1.1, TEAL),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ]))
        flow.extend((Spacer(1, 3), t, Spacer(1, 7)))

    def card(content):
        t = Table([[Paragraph(content, STYLES["card"])]], colWidths=[WIDTH])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), PALE),
            ("LINEBEFORE", (0, 0), (0, 0), 2.2, TEAL),
            ("LINEABOVE", (0, 0), (0, 0), 0.4, SUBTLE),
            ("LINEBELOW", (0, 0), (0, 0), 0.4, SUBTLE),
            ("LEFTPADDING", (0, 0), (0, 0), 11),
            ("RIGHTPADDING", (0, 0), (0, 0), 11),
            ("TOPPADDING", (0, 0), (0, 0), 7),
            ("BOTTOMPADDING", (0, 0), (0, 0), 7),
        ]))
        flow.extend((t, Spacer(1, 6)))

    def link(url, label):
        return f'<a href="{url}" color="#1B365D"><u>{label}</u></a>'

    def new_page(kicker, title):
        flow.append(PageBreak())
        section(kicker, title)

    p("I. EXECUTIVE SUMMARY &amp; PROBLEM STATEMENT", "kicker")
    p(TITLE, "title")
    p(f"<b>{AUTHORS}</b> &nbsp;&nbsp;|&nbsp;&nbsp; MSBD 5017 Final Project", "small")
    p("Curve 3pool is an Ethereum pool for swapping DAI, USDC and USDT. In a replay of the March "
      "2023 USDC depeg, a model reported that USDC's share of the pool fell. The archived balances "
      "showed a rise of 18.42 percentage points. An analyst relying on the report would record the "
      "wrong direction of change.", "lead")
    p("The agent selects tools, assembles queries and submits candidate claims. The verifier checks "
      "their values and evidence against archived observations. The decision layer uses the released "
      "claims and requests human review when a required input is missing.")
    p(f"On the fixed questions, a deterministic template given the predefined queries published "
      f"{template_delivery['correctly_published']}/{template_delivery['answerable_claims']} correct claims "
      f"and resolved {template_delivery['correct']}/{template_delivery['scheduled_decisions']} decisions. "
      "The model experiments test how reliably an agent assembles those inputs during an investigation.")
    p(f"1. <b>Evidence guidance improved reproducibility.</b> Across 48 scheduled answer slots under "
      f"the same tasks, data, model and budget, the ordinary prompt produced {g} ({g_pct:.1f}%) "
      f"correct and reproducible answers, compared with {e} ({e_pct:.1f}%) with evidence guidance.", "item")
    p(f"2. <b>A fixed rule and logistic regression had the lowest modeled cost.</b> Each averaged "
      f"{float(policies['rule']['average_cost']):.2f} scenario units per decision in the "
      f"{historical['decisions']}-decision historical replay. Both neural variants averaged "
      f"{float(policies['tuned_encoder']['average_cost']):.2f}.", "item")
    p(f"3. <b>Completing citations cut human referrals.</b> The verifier restored eligible answers after "
      f"filling in their missing evidence IDs and checking them again. Referrals fell from "
      f"{totals['baseline']['to_human']} to {totals['recovery']['to_human']} across {n_cases} paired decisions "
      f"in three held-out windows. Both paths recorded zero automatic errors.", "item")


    p("4. <b>The required deliverable changed which configuration cost least.</b> Qwen Max handled "
      "all 54 decisions under the original rules. When the peak decision also required its paired quote, "
      "GPT-6.2 Sol had the lowest estimated API and review cost among the model workflows.", "item")
    table(["Member", "Primary responsibilities and deliverables"], [
        ["<b>HE Yuequn</b>", "Implemented the core code for both versions, reviewed the first version, and verified the second. Prepared the presentation slides and wrote the technical report."],
        ["<b>WANG Hanyang</b>", "Developed the project proposal and verified both versions. Reviewed the second version, proposed substantial revisions, and worked with the team on the edits. Delivered the final presentation."],
        ["<b>WU Yuxuan</b>", "Verified the first version and delivered the interim presentation."],
    ], [104, WIDTH - 104])

    new_page("II. BUSINESS &amp; MARKET ANALYSIS", "Reviewing liquidity alerts in practice")

    p("DeFi risk analysts and on-chain researchers sign off on incident reports under time pressure. "
      "Before releasing a reported peak-imbalance hour and size-specific quote, they need to know "
      "which blocks support both answers and whether the calculations reproduce.", "lead")
    p("Sizing a first group of potential users", "h2")
    p("On 27 November 2026, Morpho's public dashboard listed <b>41 curators</b> [1]. Its vault directory "
      "identified at least <b>five distinct curators</b> managing USDC or USDT vaults [2]. Our pilot shortlist "
      "comprises Steakhouse Financial, Gauntlet, Sentora, Galaxy Curation and Keyrock. Outreach would identify "
      "which teams investigate on-chain liquidity alerts, monitor Curve exposure and have an analyst who can "
      "run the pilot alongside the team's current sign-off process.")
    p("How an analyst checks a reported peak", "h2")
    table(["Available approach", "What the analyst gets", "What still needs checking"], [
        ["Public analytics query", "A shared query such as Dune's Curve3Pool Balance Data [3].",
         "Which block interval, token units and trade size support the exact claim in the report?"],
        ["Fixed local script", "Deterministic reproduction of pre-coded queries without model calls.",
         "Engineers implement each new query and maintain its checks as schemas change."],
        ["This workflow", "A structured numerical answer with evidence IDs and a replayable publication verdict.",
         "A human reviewer reconstructs the answer from the underlying observations when a decision still lacks a verified input."],
    ], [110, 185, WIDTH-295])
    p("<b>Table 1.</b> Three ways to audit a liquidity alert. Fixed-script benchmark coverage is evaluated in Section III.", "caption")
    p("Shadow pilot with one risk team", "h2")

    p("Run a shadow pilot alongside one team's existing process. Start with a past liquidity alert and "
      "have the analyst confirm the peak hour and size-matched quote. On subsequent alerts, record review "
      "minutes, referrals and incorrect releases in both workflows. Use those results to discuss pilot pricing "
      "with the first team and recruit another curator with a comparable review process.")
    p("Sources accessed 27 November 2026. [1] " + link("https://data.morpho.org/curation", "Morpho, Curation")
      + ". [2] " + link("https://app.morpho.org/vaults", "Morpho, Vaults") + ". [3] "
      + link("https://dune.com/queries/2148264", "Dune, Curve3Pool Balance Data") + ".", "caption")


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  ORIGINAL DESIGN AND BASELINE", "From initial design to the first measured system")

    p("The original proposal focused on the March 2023 USDC depeg. It paired an agent that linked "
      "Curve 3pool balances and swap quotes to Ethereum blocks and formulas with an off-chain verifier "
      "and a local smart contract that recorded the evidence manifest hash. The proposed reports recorded "
      "the query, numerical result, unit and evidence IDs so an analyst could replay the calculation from the archive.")
    p("After written proposal feedback, the first measured version added the November 2022 FTX window. "
      "We compared a deterministic template and two model prompts on fixed tasks. The primary verifier "
      "(<b>V1</b>) recomputed numerical answers from the primary RPC archive. The dual-source verifier "
      "(<b>V2</b>) checked a second RPC archive before publication.")
    p("The same reports, with and without a publication check", "h2")
    p("We replayed the generated reports across three operational research decisions: labeling the "
      "direction of USDC share change, selecting a follow-up investigation hour, and deciding whether "
      "to trigger a concentration alert.")
    table(["Decision input", "Correct automatic", "Wrong automatic", "Sent to review"], [
        [label, historical[key]["correct"], historical[key]["wrong"], historical[key]["deferred"]]
        for key, label in (("raw", "Available model output"), ("verified", "Claims published by V2"))
    ], [WIDTH-258, 86, 86, 86])
    p(f"<b>Table 2.</b> Both paths used the same {historical['decisions']} scheduled decisions from the "
      "November 2022 FTX and March 2023 USDC windows. Each row sums to 36. "
      "The replay logged referrals without measuring review time or reviewer outcomes.", "caption")

    p(f"With V2, automatic errors fell from {historical['raw']['wrong']} to {historical['verified']['wrong']} "
      f"and referrals rose from {historical['raw']['deferred']} to {historical['verified']['deferred']}. "
      f"V2 caught the direction error and referred {historical['correct_sent_to_review']} correct decisions "
      "with incomplete citations. We then tested when the stakes justified verification and when the archive "
      "could supply missing citations.")


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  BENCHMARK", "Benchmark for independent verification")

    p("The benchmark fixes what counts as an answer, tests whether separate checks catch shared arithmetic "
      "errors, and measures when review is worth its cost.")
    table(["Evaluation risk / design question", "What we implemented", "How we tested it"], [
        ["Can two checks share the same mistake?",
         "Cross-check a second RPC capture (V2) and recompute covered balance metrics with separate exact-fraction arithmetic.",
         "Inject shared calculation errors and replay matched clean controls."],
        ["Can a system score well by answering less?",
         "Fix required answer slots and token budgets. Score omissions and refusals against checked references.",
         "Compare prompts on identical scheduled tasks and completed pairs."],
        ["When do the stakes justify a review?",
         "Compare direct use, verification and human referral under explicit error-loss and review-cost assumptions.",
         "Replay six routing policies on the 36 historical decisions (Table 5)."],
        ["Can a small model route cases more cheaply?",
         "Compare a fixed rule, logistic regression and two tabular encoder training setups.",
         "Cross-validate by holding out an entire historical event at a time (Table 5)."],
    ], [132, 192, WIDTH-324])
    p("<b>Table 3.</b> Rows 1-2 address written proposal feedback; rows 3-4 address the instructor's "
      "follow-up suggestions on intervention timing and lightweight routing.", "caption")
    p("Scoring every scheduled answer slot", "h2")
    p("The historical benchmark spans six tasks and 51 hourly snapshots across both events. Prompts G "
      "and E share the same DeepSeek Flash model (deepseek-flash), tools, evidence and budget ceilings.", "small")
    table(["Outcome", "Ordinary prompt (G)", "Evidence guidance (E)"], [
        ["Reports submitted / scheduled", *(f'{groups[k]["successful_submissions"]}/{groups[k]["scheduled_runs"]}' for k in ("G", "E"))],
        ["Correct before verification", *(f'{groups[k]["correct"]}/{groups[k]["answerable"]}' for k in ("G", "E"))],
        ["Correct and reproducible", g, e],
        ["Correct and published", *(f'{groups[k]["published_correct"]}/{groups[k]["answerable"]}' for k in ("G", "E"))],
    ], [WIDTH-205, 101, 104])

    p("<b>Table 4.</b> Each prompt had 48 scheduled slots (16 answerable slots repeated three times). "
      "The totals include five answerable slots from two G runs that reached the token budget.", "caption")
    template = formal["template"]
    p(f"<b>Fixed-script baseline.</b> One pass on the six tasks reproduced all "
      f"{template['reproducible_correct']}/{template['answerable']} answerable slots and correctly "
      f"marked {template['justified_refusal']}/{template['unanswerable']} as unanswerable. In the three later "
      f"windows, the template used the predefined queries and published {template_delivery['correctly_published']}/"
      f"{template_delivery['answerable_claims']} correct claims across the repeated schedule. The decision "
      f"rules obtained {template_delivery['correct']}/{template_delivery['scheduled_decisions']} correct decisions.", "small")
    p("<b>Completed pairs.</b> In 16 completed pairs, both prompts got 40/43 answers right. "
      "Correct and reproducible answers rose from 34/43 with G to 39/43 with E.", "small")
    p("<b>Reference answers.</b> A consolidated workbook records the historical review, with reviewer independence unverified. In each held-out "
      "window, two human reviews agreed with dual-source recomputation on all nine reference items.", "small")
    p("<b>Shared arithmetic.</b> Both verifiers accepted all six injected errors when they shared the same "
      "formula. The independent balance check blocked all six and retained all six clean controls.", "small")


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  SYSTEM ARCHITECTURE", "From recorded blocks to verified claims")

    p("The historical study and June holdout bind separate Alchemy and dRPC recordings. The public "
      "three-window replay starts from archived normalized snapshots. V2 checks both snapshots at "
      "the evidence blocks. A separate exact-fraction implementation recomputes supported balance and "
      "imbalance metrics. Peak checks use every eligible sampled block after deduplication. Quote checks "
      "use the saved contract-call outputs for the requested trade size.")
    flow.append(Workflow())
    p("<b>Figure 1.</b> Both branches start from the same candidate claims. The recovery branch "
      "fills eligible citation gaps before the common checks. The published answer is generated "
      "from the structured claims that pass those checks.", "caption")
    p("EvidenceRegistry registers the demonstration manifest hash and URI on a local Ganache "
      "chain (chain ID 1337). The demo reads back the record, rejects duplicate registration and checks "
      "that a changed manifest has a different digest. The verifier recomputes numerical claims off-chain.")
    p("The contract is in baseline/contracts/EvidenceRegistry.sol. The local demo and receipt are "
      "baseline/contracts/anchor.mjs and baseline/results/current_chain/anchor.json.", "small")

    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  RISK AND COST", "Routing by expected intervention cost")

    p("The instructor suggested weighing potential errors against the cost of intervention and testing a "
      "lightweight routing model. We replayed the 36 decisions in Table 2, using direct release and "
      "verification of every case as the two baselines.")
    p("The fixed rule uses error rates set by task type. The learned policies estimate error risk from "
      "fields available before verification. Each policy chooses the action with the lowest expected cost.")
    p("&bull; <b>Direct use</b> incurs the expected loss from an incorrect decision.<br/>"
      "&bull; <b>Verification</b> adds checking and expected review costs to remaining error loss.<br/>"
      "&bull; <b>Human review</b> adds staff time to the expected loss from errors after review.", "small")
    p("Direct use costs 0.30 expected units for a follow-up hour at 2% error risk. A proposed no-alert "
      "at 5% error risk has an expected cost of 10 units with direct use and 3.45 units with verification.", "small")
    p("Lightweight routing models", "h2")
    p("We tested logistic regression, a frozen tabular encoder with a trained head, and an encoder "
      "with its final layer and head tuned together. Each model trained on one event and was "
      "evaluated on the other. Repeated runs from the same event stayed together.")
    labels = (
        ("raw", "Use available model output (baseline)"), ("verified", "Verify every case (baseline)"),
        ("rule", "Fixed risk-cost rule"), ("logistic", "Logistic regression"),
        ("frozen_head", "Frozen encoder, trained head"),
        ("tuned_encoder", "Final encoder layer and head tuned"),
    )
    table(["Policy", "Human referrals", "Automatic errors", "Cost / decision"], [
        [label, r["to_human"], r["auto_error"], f'{float(r["average_cost"]):.2f}']
        for key, label in labels for r in (policies[key],)
    ], [WIDTH-247, 82, 82, 83])
    p("<b>Table 5.</b> Referrals and automatic errors from the 36-decision replay (costs in modeled "
      "scenario units). The scenario assigns 5 min per review at 1 unit/min, 0.2 units per verification, 2% residual "
      "review error rate, 200 units per missed concentration alert, and 40 units per false alert. Routing "
      f'assumes {scenario["verification_referral_probability"]:.0%} of verified cases go to review and '
      f'{scenario["verification_fraction_errors_missed"]:.0%} of direct-use error loss remains after verification.',
      "caption")

    p("The fixed rule and logistic regression each referred two cases at 0.65 units per decision. "
      "The two neural variants each referred four at 1.18 units, so tuning the final layer yielded the "
      "same modeled cost as training the head alone. The two training folds had one error in 18 cases "
      "and zero errors in 17 cases, limiting what the models could learn about rare errors.")
    p("Under these assumptions, verifying every case breaks even against direct use once avoided error loss "
      f'reaches {replay["break_even_raw_to_verified"]["break_even_avoided_loss_perfect_review"]:.1f} units '
      f'(perfect review) or {replay["break_even_raw_to_verified"]["break_even_avoided_loss_configured_review"]:.1f} '
      "units (default 2% review error).", "small")


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  EVIDENCE RECOVERY", "Completing citations reduced referrals")

    p("An audit found correct answers that publication withheld because they cited too few observations. "
      "We added a deterministic step that fills eligible gaps from the frozen archive and checks the "
      "updated report against both sources, the arithmetic and the claim dependencies. Recovery requires "
      "the query and result to reproduce, the data hash and formula version to match, and the existing "
      "citations to form a nonempty subset of the required IDs.")
    p("Worked example: a correct peak with incomplete evidence", "h2")
    p(f"On {jdate}, H02_G_1 placed the sampled peak at <b>{peak_hour} UTC</b> with one citation. "
      f"The window maximum requires all {len(recovered_ids)} eligible hourly observations. "
      "The verifier withheld the peak and its dependent quote and referred the follow-up decision.")
    p("Recovery added the missing evidence IDs to a copy and repeated the checks. The verified peak "
      f"supported the {quote_hour} UTC quote of <b>{Decimal(quote['value']):.6f} USDT per USDC</b> "
      "for a 100,000 USDC input. The system then selected the follow-up hour automatically.")
    table(["Check", "Cases", "Result"], [
        ["Historical claim replay", "36 scheduled model runs",
         f'{recovered_formal["total_recovered_correct"]} correct claims restored '
         f'({recovered_formal["direct_attribution_recoveries"]} with missing citations and '
         f'{recovered_formal["cascade_dependency_recoveries"]} dependent claims).'],
        ["Fault checks and controls", "56 cases to withhold and 34 clean controls",
         f'{fault["total_fault_false_accepts"]} false accepts. All 34 clean controls passed.'],
    ], [122, 164, WIDTH-286])
    p("<b>Table 6.</b> Historical claim recovery and scripted fault-injection safety checks.", "caption")
    original_reviews = replay["baseline_decision_counts"]["deferred"]
    recovered_reviews = replay["recovered_decision_counts"]["deferred"]
    p(f"On the same {historical['decisions']} historical decisions from Table 2, recovery cut referrals from "
      f"{original_reviews} to {recovered_reviews} with zero observed automatic errors in either path.", "small")
    p("Paired comparison across three held-out windows", "h2")

    def automatic_error_comparison(base, recovered):
        return pair(*(f"{r['auto_error']}/{r['auto_completed']}" for r in (base, recovered)))

    rows = []
    for day, result in summaries.items():
        base, rec = (result["arms"][a] for a in arms)
        rows.append([day, base["cases"], pair(base["to_human"], rec["to_human"]),
                     automatic_error_comparison(base, rec),
                     pair(base["published_correct_claims"], rec["published_correct_claims"])])
    rows.append(["<b>Total</b>", n_cases, refs,
                 automatic_error_comparison(totals["baseline"], totals["recovery"]), pubs])
    table(["Window", "Paired decisions", "Referrals", "Automatic errors", "Correct claims published"], rows,
          [102, 82, 83, 90, WIDTH-357])
    p("<b>Table 7.</b> Full verification compared with full verification plus recovery on the same reports. "
      "Each window uses 18 reports and yields six direction, six peak-hour and six alert decisions. Error rates "
      "divide by automatic decisions. The last column counts individual published claims.", "caption")
    p("False alerts and correct automatic alerts", "h2")
    neg = alert["by_window"][jdate]["baseline"]
    ap = alert["pooled_decision_counts"]

    p(f"Both paths gave <b>{neg['false_positives']}/{neg['reference_no_alert']}</b> false alerts on six "
      "repeats of June's single negative reference case. October and January each supplied one positive "
      f"event case, repeated six times. Correct automatic alerts rose from {ap['baseline']['true_positives']} "
      f"to {ap['recovery']['true_positives']} across those two windows.")


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  RESOURCES AND LIMITS", "API charges, review time and latency")
    p("Evidence recovery operates locally on archived reports with zero additional LLM calls. Table 8 "
      "separates measured model billing, observed human review time and local verification latency.")
    p("The June archive includes 11 reports from first attempts and 7 produced after retries; both "
      "publication paths evaluated the exact same saved reports.", "small")
    table(["Resource", "Recorded result", "Measurement scope"], [
        ["DeepSeek API charges<br/>(November 2026)", f"<b>CNY {money_short}</b> (exact: {money_exact}) across all three held-out windows. Recovery used zero extra calls.",
         f'Billing export matches {billing["provider_usage"]["request_count"]} requests with usage; '
         f'{billing["requests_without_reported_usage"]} failed requests reported no tokens.'],
        ["Human review time", f'<b>{minutes}</b> across two correct reviews '
         f'({elapsed(recorded[0]["seconds"])} and {elapsed(recorded[1]["seconds"])}).',
         "Both cases were referrals from the June verification-only path."],
        ["Local verification latency", f"<b>+{t1} ms</b> (Oct) and <b>+{t2} ms</b> (Jan), "
         "median added wall time per report.",
         f'{sum(x["pairs"] for x in timing_rows)} paired measurements across {timing["rounds"]} timed rounds '
         "(covering local verification and publication)."],
    ], [108, 188, WIDTH-296])

    p("<b>Table 8.</b> Both paths use the same billed reports. The review times apply to the two observed "
      "June referrals. Local timing covers verification and publication in October and January.", "caption")
    p("Evaluation scope", "h2")
    p("The evaluations cover one pool and three decision types. Repeated runs within a window share "
      "the same event data. The paired citation-recovery experiment used DeepSeek, while the next "
      "section compares four report-generating configurations on the same three windows. The routing "
      "strategies were evaluated on the two development events. A live trading study would measure "
      "fills, gas costs and returns.")
    p("Future work", "h2")
    p("Freeze the routing policy and test it on new market events—including multiple independent "
      "non-alert windows to bound false-positive rates—then benchmark it side-by-side against an "
      "analyst's existing workflow, logging review minutes and release errors directly.")


    p("December model comparison settings", "h2")
    table(["Model and request ID", "API source", "Requested reasoning"], [
        ["DeepSeek V4.1 Flash<br/><font name='Courier' size='8'>deepseek-flash</font>",
         "DeepSeek official Chat Completions<br/>api.deepseek.com/chat/completions",
         "Disabled<br/>thinking.type = disabled"],
        ["Qwen 3.8 Flash<br/><font name='Courier' size='8'>qwen3.8-flash</font>",
         "Alibaba Cloud Model Studio (Bailian), Beijing workspace<br/>/compatible-mode/v1/chat/completions",
         "Disabled<br/>enable_thinking = false"],
        ["Qwen 3.8 Max<br/><font name='Courier' size='8'>qwen3.8-max</font>",
         "Alibaba Cloud Model Studio (Bailian), Beijing workspace<br/>/compatible-mode/v1/chat/completions",
         "Disabled<br/>enable_thinking = false"],
        ["GPT-6.2 Sol<br/><font name='Courier' size='8'>gpt-6.2-sol</font>",
         "BeeHears Responses gateway, GPT - Codex 0.1x<br/>ai.beehears.com/v1/responses",
         "Low<br/>reasoning.effort = low"],
    ], [119, WIDTH - 231, 112])
    p(f"<b>Table 9.</b> Settings sent in the API requests. In the selected GPT cohort, BeeHears reported "
      f"reasoning tokens for {gpt_reasoning['reported_calls']}/{gpt_reasoning['selected_calls']} calls, "
      f"with a positive count in {gpt_reasoning['nonzero_calls']} calls.", "caption")

    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  MODEL COMPARISON",
             "Verified claims and decision coverage")
    p(f"The December comparison uses {report_count} reports per configuration. Three windows, "
      "three tasks, two prompts and three repetitions define the schedule. Each event supplies one "
      "reference for each of three decision rules. The original DeepSeek and Qwen Max runs used a "
      "48,000 input token limit. The updated Qwen Flash and Sol runs used 64,000. Six Sol reports "
      "came from targeted reruns allowing up to 6,144 output tokens per call, some with JSON Schema.")
    p("Decision coverage at a shared token budget", "h2")
    p(f"At 48,000 input tokens, Qwen Flash referred {qwen_pair['flash_referrals_after_budget_stop']} decisions "
      f"after budget stops and {qwen_pair['flash_referrals_after_submission']} after submission. For the "
      f"{qwen_pair['both_submitted']} decisions with completed reports from both models, Max correctly "
      f"automated {qwen_pair['max_correct']} and Flash {qwen_pair['flash_correct']}.")
    table(["Model", "Correct and reproducible", "Correctly published", "Correct automatic",
           "Referred", "Automatic errors"], [
        [MODEL_NAMES[model], f'{row["raw_correct_reproducible"]}/{claim_count}',
         f'{row["published_correct"]}/{claim_count}', f'{row["correct_auto_decisions"]}/{decision_count}',
         f'{row["referrals"]}/{decision_count}',
         f'{row["auto_errors"]}/{row["correct_auto_decisions"] + row["auto_errors"]}']
        for model, row in selected.items()
    ] + [["Fixed-query template",
          f'{template_delivery["correct_and_reproducible"]}/{claim_count}',
          f'{template_delivery["correctly_published"]}/{claim_count}',
          f'{template_delivery["correct"]}/{decision_count}',
          f'{template_delivery.get("deferred", 0)}/{decision_count}',
          f'{template_delivery.get("wrong", 0)}/{template_delivery["correct"] + template_delivery.get("wrong", 0)}']],
          [105, 88, 82, 76, 62, WIDTH - 413])
    p("<b>Table 10.</b> The model configurations completed 54 reports each. The fixed-query template "
      "uses predefined queries. Reproducibility is scored before recovery. Other columns use the recovered "
      "reports. Automatic errors are divided by decisions handled automatically.", "caption")
    table(["Decision rule or deliverable", "DeepSeek<br/>V4.1 Flash", "Qwen<br/>3.8 Flash",
           "Qwen<br/>3.8 Max", "GPT-6.2<br/>Sol", "Fixed-query<br/>template"], [
        [label, *[f"{automatic[model][rule]}/{rule_totals[rule]}" for model in MODEL_NAMES],
         f'{template_delivery["correct_by_rule"][rule]}/{rule_totals[rule]}']
        for rule, label in decision_rules.items()
    ] + [["Peak hour and paired quote", *[
        f'{quote_delivery[model]["correct_peak_and_quote"]}/{quote_delivery[model]["scheduled_peak_decisions"]}'
        for model in MODEL_NAMES],
        f'{template_quote["correct_peak_and_quote"]}/{template_quote["scheduled_peak_decisions"]}']],
          [123, 77, 73, 73, 71, WIDTH - 417])
    p("<b>Table 11.</b> Correct automatic outcomes out of scheduled decisions. The last row requires "
      "publication of both the peak hour and the paired swap quote for the same 18 peak tasks. "
      "We score the published results against the frozen references.", "caption")
    gpt = selected["gpt-6.2-sol"]
    deepseek = selected["deepseek-flash"]
    max_quotes = quote_delivery["qwen3.8-max"]
    gpt_quotes = quote_delivery["gpt-6.2-sol"]
    p("Coverage depends on the required result", "h2")
    p(f"Among the four model configurations, Sol led on reproducibility before recovery ({gpt['raw_correct_reproducible']}/{claim_count}). "
      f"DeepSeek led on correct releases after recovery ({deepseek['published_correct']}/{claim_count}). "
      f"Qwen Max correctly automated each of the {decision_count} original decisions. "
      f"When the peak task required a paired quote, Max delivered both items in "
      f"{max_quotes['correct_peak_and_quote']}/{max_quotes['scheduled_peak_decisions']} cases "
      f"and Sol in {gpt_quotes['correct_peak_and_quote']}/{gpt_quotes['scheduled_peak_decisions']}.")

    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  ECONOMIC EVALUATION",
             "Projected review costs by configuration")
    p(f"Two June peak-hour reviews took {elapsed(recorded[0]['seconds'])} and {elapsed(recorded[1]['seconds'])}. "
      f"HKD {latest_models['labor_hkd_per_hour']}/hour at CNY {latest_models['cny_per_hkd']} per HKD gives "
      f"CNY {hourly_cny:.3f}/hour. The mean of {mean_review_seconds:.0f} seconds gives CNY {cny_per_review:.2f} per review.")
    costs_for_chart = []
    cost_rows = []
    for model, (api, labor) in model_costs.items():
        regular_total = api + labor
        quote_total = api + cny_per_review * quote_referrals[model]
        cost_rows.append([MODEL_NAMES[model], f"{api:.4f}", selected[model]["referrals"], f"{regular_total:.2f}",
                          quote_referrals[model], f"{quote_total:.2f}"])
        costs_for_chart.append((MODEL_NAMES[model], regular_total, quote_total))
    template_referrals = template_delivery.get("deferred", 0)
    cost_rows.append(["Fixed-query template", "0.0000", template_referrals, "Unmeasured",
                      template_referrals + template_quote["additional_referrals"], "Unmeasured"])
    table(["Workflow", "Estimated API cost (CNY)", "Original referrals", "Original total (CNY)",
           "Referrals with swap quote required", "Total when a swap quote is required (CNY)"],
          cost_rows, [104, 75, 63, 71, 81, WIDTH - 394])
    p("<b>Table 12.</b> Both totals cover all 54 scheduled decisions and combine estimated API expense "
      "with modeled review labor. The swap quote requirement applies to the 18 peak tasks. A missing "
      "published peak or quote sends the decision to review. The fixed-query template makes zero model "
      "API calls. Its local execution and maintenance costs are unmeasured.", "caption")
    p(f"Sol's CNY {Decimal(gpt_costs['retained_report_api']):.4f} estimate covers the selected reports. "
      f"BeeHears debited {gpt_billing['campaign_debit_credits']} credits for the full campaign, including "
      f"probes and retries. At CNY {gpt_costs['per_credit']} per credit, that is approximately "
      f"CNY {Decimal(gpt_costs['campaign_api']):.4f}.", "small")
    p(f"Under the original rules, Max's CNY {qwen_api_premium:.2f} API premium over Flash breaks even "
      f"at CNY {qwen_break_even_review_cost:.3f} per avoided review. With the quote requirement, Max "
      f"refers {quote_referrals['qwen3.8-max']} decisions and Sol refers {quote_referrals['gpt-6.2-sol']}. "
      "Sol has the lowest estimated total among the four model workflows in that scenario. Quote review time "
      "remains unmeasured.", "small")
    figure = review_cost_figure(costs_for_chart)
    flow.append(figure)
    if chart_output is not None:
        chart_output.parent.mkdir(parents=True, exist_ok=True)
        renderSVG.drawToFile(figure, str(chart_output))
    p(f"<b>Figure 2.</b> Estimated model-workflow cost under both decision rules. The all-human "
      f"scenario for 54 original decisions costs CNY {all_review_cost:.2f} at the observed mean.", "caption")
    table(["June case", "Reference", "Human", "DeepSeek Flash", "Qwen Flash", "Qwen Max", "GPT-6.2 Sol"], [
        [obs["case_id"], outcomes["deepseek-flash"][WINDOWS[0], obs["case_id"]]["expected"][11:16],
         f'{"Correct" if obs["correct"] else "Incorrect"}<br/>{elapsed(obs["seconds"])}',
         *[{"correct": "Correct", "deferred": "Referred", "wrong": "Incorrect"}[
             outcomes[model][WINDOWS[0], obs["case_id"]]["outcome"]] for model in MODEL_NAMES]]
        for obs in recorded
    ], [83, 58, 69, 75, 68, 66, WIDTH - 419])
    p("<b>Table 13.</b> Observed human outcomes and model outcomes for the same two June peak-hour "
      "decisions. The reference hour is in UTC. Each human timing covers one decision.", "caption")

    new_page("IV. TOKENOMICS AND INCENTIVES", "Intentional no-token design")

    p("The system issues no native token. Teams can run the verifier themselves or pay for a hosted "
      "service covering API and compute costs. The EvidenceRegistry provides optional evidence-hash "
      "anchoring. The proposed pilot measures the service's value in review minutes and incorrect releases.")
    new_page("V. SOURCE CODE", "Public repository and testing instructions")
    p("Public repository: " + link("https://github.com/lowcurry/5017-group-project",
      "https://github.com/lowcurry/5017-group-project") + ".", "body")

    p("Replay the saved reports locally with Python 3.10 or later. June can also be reconstructed "
      "from the public Alchemy and dRPC raw recordings listed in docs/CONFIRMATION.md. The October "
      "and January public inputs are the archived normalized observations.")
    p("&bull; <b>baseline/experiments/formal_v1/</b> contains the prompt benchmark and its results.<br/>"
      "&bull; <b>decision_cost/results/</b> contains routing costs, model timings and per-case outcomes.<br/>"
      "&bull; <b>audit/holdout_validation/</b> contains the paired experiments, billing and timing logs.", "small")
    p("<b>Testing and build instructions.</b> Run the command below from the repository root to reproduce "
      "both publication paths for all 54 holdout reports. The root <b>README.md</b> lists the other offline checks "
      "and shows how to compile, deploy and test EvidenceRegistry in a working copy of baseline/.")
    flow.append(Preformatted("python3 -B audit/holdout_validation/replay.py", STYLES["code"]))
    p("Use <b>audit/model_comparison/</b> in the source tree for this edition. The following commands "
      "score the original runs and the updated Qwen Flash and Sol cohorts, then reproduce the "
      "fixed-query baseline and paired-quote results. The delivery replay routes on published claims "
      "and uses reference answers for scoring.", "small")
    flow.append(Preformatted(
        "mc=audit/model_comparison\n"
        'python3 -B "$mc/score.py" --archive "$mc/results" --output /tmp/curve-original\n'
        'python3 -B "$mc/current_results.py" --output /tmp/curve-current\n'
        'python3 -B "$mc/report_delivery.py" --output /tmp/delivery-results.json',
        STYLES["code"]))
    main_report_end = len(flow)
    p("Build and test the local contract", "h2")
    p("In a working copy of baseline/, install locked dependencies with pnpm install --frozen-lockfile --ignore-scripts. "
      "Run pnpm run anchor to compile and deploy EvidenceRegistry to the in-memory chain, register the "
      "manifest hash and read it back (printing PASS and the new receipt path). Run pnpm run test:contract "
      "to verify receipt-writing behavior. Full setup commands are documented in the root README.", "small")
    p("Artifact and reproducibility overview", "h2")
    table(["Evaluation stage", "Core module &amp; archived output", "Verification method"], [
        ["Benchmark coverage &amp; shared arithmetic",
         "baseline/experiments/formal_v1/ &amp; baseline/audit/arithmetic_faults/",
         "Replay formal benchmark and publication guard suite"],
        ["Baseline decision replay (Table 2)",
         "baseline/audit/decision_replay_20261112/",
         "Replay 36 historical decisions (raw vs. V2)"],
        ["Risk-cost routing policies (Table 5)",
         "decision_cost/evaluation.py &amp; decision_cost/scenario.json",
         "Re-run cross-event evaluation and policy summary"],
        ["Citation recovery &amp; fault suite (Table 6)",
         "audit/evidence_recovery/run_all.py &amp; results/",
         "Replay 36 runs plus 90 scripted safety cases"],
        ["Held-out paired windows (Table 7)",
         "audit/holdout_validation/ (replay &amp; alert metrics)",
         "Reproduce 54 paired publications and alert metrics"],
        ["Measured billing, timing &amp; latency (Table 8)",
         "audit/holdout_validation/ reconciled JSON logs",
         "Cross-check billing export, review logs and timed runs"],
    ], [134, 198, WIDTH - 332])
    p("<b>Table 9.</b> Mapping between reported evaluation stages, repository modules and offline verification procedures.", "caption")
    new_page("APPENDIX A  /  METHODOLOGY &amp; STATISTICAL DETAILS", "Verification definitions and sensitivity bounds")
    p("A.1 Reproducibility criteria", "h2")
    p("To count as correct and reproducible, a structured claim must match the specified query, numerical "
      "value, unit and target timestamp, while explicitly naming all required evidence IDs, the bound "
      "dataset digest and the formula version. Because observations are sampled hourly, any reported peak "
      "refers strictly to the sampled hours; intraday peaks occurring between snapshots remain unobserved. "
      f'As a deterministic sanity check, our rule-based template reproduced all {formal["template"]["reproducible_correct"]} '
      "answerable benchmark components without invoking an LLM.")
    p("A.2 Deterministic citation recovery eligibility", "h2")
    p("Citation recovery is strictly scoped so it cannot alter a claim's numerical value or bypass safety "
      "checks. A claim is eligible only when the verifier returns "
      '<font name="Courier" size="8.8">incomplete_attribution</font>, the query, value and unit already '
      "match the recomputed result, the claim binds to the frozen dataset digest and formula version, and "
      "its cited evidence forms a nonempty strict subset of the required observations. Recovery appends "
      "missing IDs to a separate copy of the report, logs every added ID, and re-runs all dual-source, "
      "arithmetic and dependency checks; any claim that still fails or has an unresolved dependency remains withheld.")
    p("A.3 Fault-injection suite and statistical uncertainty bounds", "h2")
    p("The scripted fault suite comprises 90 test cases across three groups: 32 frozen baseline fault cases, "
      "18 shared-arithmetic fault cases and 40 recovery extension cases (34 clean controls and 56 cases "
      "that must be withheld). All 34 controls passed and 0 of the 56 invalid cases were falsely accepted.")
    p("Across the 11 automatic historical concentration decisions, each of the four selective policies "
      "recorded zero observed errors. Under an independence assumption, one-sided 95% upper bounds on the "
      "true error rate are 23.84% (Clopper-Pearson) and 15.69% (Jeffreys), while a uniform Beta(1,1) prior "
      "yields a 7.69% posterior mean and a 22.09% upper bound (note that repeated runs within an event "
      "share underlying snapshots). Raising the default 5% high-risk error assumption to 7.69%, 15.69% or "
      "23.84% increased the unrecovered fixed rule's modeled cost from 0.65 to 1.46 scenario units; with "
      "citation recovery enabled, the fixed rule averaged 0.71 units and full verification averaged 0.78 units "
      "across those same three assumptions. Holdout false-positive rates use only reference negatives in the denominator.")
    p("A.4 Historical quote-scaling replay", "h2")
    p("Across all 50 frozen blocks tested in the quote-screening replay (out of the 51 archived hourly "
      "snapshots), linearly scaling up a 1,000 USDC swap quote overestimated the size-matched 100,000 USDC "
      "contract quote at every block. Across the five tested haircut thresholds (1 to 50 bps), however, "
      "both quote methods produced identical eligibility decisions; further errata and sensitivity details "
      "are documented in baseline/REPORT_ERRATA.md.")
    p("A.5 Data integrity and archival provenance", "h2")
    p("All historical benchmark scores and replay tables in this report are anchored to the frozen dataset "
      'snapshot with SHA-256 digest <font name="Courier" size="8.2">'
      f'{formal["freeze_sha256"]}</font>. Step-by-step instructions to execute all offline checks and '
      "procedures for onboarding new held-out validation windows are maintained in the repository "
      "README.md and docs/CONFIRMATION.md.", "small")

    def footer(c, doc):
        c.setTitle(TITLE)
        c.setAuthor(AUTHORS)
        c.setStrokeColor(LINE)
        c.setLineWidth(0.5)
        c.line(MARGIN, 38, A4_W - MARGIN, 38)
        c.setFillColor(SLATE)
        if doc.page == 1:
            c.setFont("Times-Roman", 8.6)
            c.drawCentredString(A4_W / 2.0, 24, "1")
        else:
            c.setFont("Times-Italic", 8.4)
            c.drawString(MARGIN, 24, "MSBD 5017 Technical Report")
            c.setFont("Times-Roman", 8.6)
            c.drawRightString(A4_W - MARGIN, 24, str(doc.page))

    output.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(output), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                      topMargin=46, bottomMargin=54, invariant=True).build(
                          flow[:main_report_end], onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cost-chart", type=Path, help="Also export the cost figure as SVG")
    parser.add_argument("--edition", default="Technical Report | 6 December 2026")
    opts = parser.parse_args()
    build(opts.repo, opts.output or opts.repo / "MSBD5017_Final_Project_Report.pdf", opts.edition,
          opts.cost_chart)
