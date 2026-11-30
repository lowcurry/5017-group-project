"""Build the reader-first MSBD5017 report from public repository archives."""
from __future__ import annotations

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path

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
        # Both paths start with the same claims and rejoin at publication.
        self._arrow(c, 246, 276, 246, 264)
        self._arrow(c, 246, 230, 246, 218)
        c.setStrokeColor(TEAL)
        c.setLineWidth(1)
        c.line(246, 181, 246, 171)
        c.line(119, 171, 372, 171)
        self._arrow(c, 119, 171, 119, 157)
        self._arrow(c, 372, 171, 372, 157)
        c.line(119, 119, 119, 110)
        c.line(372, 119, 372, 110)
        c.line(119, 110, 372, 110)
        self._arrow(c, 246, 110, 246, 100)
        self._arrow(c, 246, 62, 246, 46)
        self._node(c, 113, 276, 266, 34, "1  Record two sources at fixed blocks",
                   "Store raw balances, quotes, units and block IDs")
        self._node(c, 113, 230, 266, 34, "2  Generate structured answers",
                   "Record each query, value, unit and evidence IDs")
        self._node(c, 113, 181, 266, 37, "3  Check numerical answers and citations",
                   "Dual-source checks (V2) + exact-fraction balance math")
        self._node(c, 9, 119, 220, 38, "4A  Baseline: verify original report",
                   "Check source agreement, arithmetic and dependencies")
        self._node(c, 262, 119, 220, 38, "4B  Recovery: complete missing citations",
                   "On incomplete_attribution, add IDs and re-verify", accented=True)
        self._node(c, 94, 62, 304, 38, "5  Publish or withhold each claim",
                   "Publish only claims that pass all required checks")
        self._node(c, 94, 8, 304, 38, "6  Use the verified claim or refer the decision",
                   "Refer to a reviewer if a required claim is withheld")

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


def build(root, output, edition):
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
    table(["Member", "Primary responsibilities and deliverables"], [
        ["<b>HE Yuequn</b>", "Core code implementation for the first and second versions; first-version review; second-version verification; presentation slide deck preparation."],
        ["<b>WANG Hanyang</b>", "Project proposal; first-version verification; post-second-version revision proposals and collaborative edits; second-version verification; final presentation delivery."],
        ["<b>WU Yuxuan</b>", "First-version verification; interim presentation delivery."],
    ], [104, WIDTH - 104])
    flow.append(Spacer(1, 2))

    p("Curve 3pool is an Ethereum pool for swapping DAI, USDC and USDT. In a replay of the March "
      "2023 USDC depeg, a model reported that USDC's share of the pool fell. The archived balances "
      "showed a rise of 18.42 percentage points. An analyst relying on the report would record the "
      "wrong direction of change.", "lead")
    p("Our investigation agent links structured numerical answers to Ethereum blocks, source observations "
      "and formulas. A separate verifier recomputes the answers from archived RPC data before they "
      "can be published. It checks two sources and runs independent arithmetic for covered balance "
      "and imbalance metrics. Interpretations in the accompanying prose require separate review.")
    p("The evaluations measured reproducibility, intervention cost and referrals.")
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


    new_page("II. BUSINESS &amp; MARKET ANALYSIS", "Who needs a second check on a liquidity alert?")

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
    p("Go-to-market: a shadow pilot with one risk team", "h2")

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


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  BENCHMARK", "A fair test of independent verification")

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
      f"marked {template['justified_refusal']}/{template['unanswerable']} as unanswerable.", "small")
    p("<b>Completed pairs.</b> In 16 completed pairs, both prompts got 40/43 answers right. "
      "Correct and reproducible answers rose from 34/43 with G to 39/43 with E.", "small")
    p("<b>Reference answers.</b> A consolidated workbook records the historical review, with reviewer independence unverified. In each held-out "
      "window, two human reviews agreed with dual-source recomputation on all nine reference items.", "small")
    p("<b>Shared arithmetic.</b> Both verifiers accepted all six injected errors when they shared the same "
      "formula. The independent balance check blocked all six and retained all six clean controls.", "small")


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  SYSTEM ARCHITECTURE", "From recorded blocks to verified claims")

    p("For each target hour, we archive the Ethereum block ID, three token balances and size-specific "
      "contract quotes from Alchemy and dRPC. V2 checks structured numerical answers against both "
      "captures, including the swap quotes. Separate exact-fraction arithmetic recomputes supported "
      "balance and imbalance metrics. Publication requires citations covering the requested observations. To verify a sampled peak, that set includes "
      "every eligible hour in the requested window.")
    flow.append(Workflow())
    p("<b>Figure 1.</b> Both paths use the same saved reports. Path 4A withholds answers with incomplete "
      "citations. Path 4B fills eligible citation gaps on a copy, then repeats source, arithmetic "
      "and dependency checks before publication.", "caption")
    p("<b>On-chain registry contract.</b> The local demo calls <b>register</b> to store the archive manifest "
      "hash and URI. Auditors call <b>exists</b> to confirm registration and <b>lookup</b> to retrieve the record. "
      "They compare the stored hash with the archived manifest to check integrity. Off-chain verification "
      "checks whether the numerical answers reproduce.")
    p("The contract is in baseline/contracts/EvidenceRegistry.sol. The demo uses baseline/contracts/anchor.mjs "
      "and records the deployment in baseline/results/current_chain/anchor.json.", "small")


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  RISK AND COST", "When is verification worth the cost?")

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
    p("Does training a lightweight model lower that cost?", "h2")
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
      "updated report against both sources, the arithmetic and the claim dependencies.")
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
      "repeats of June's single negative reference case. October and January contained 12 positive "
      f"reference cases and zero negatives. Correct automatic alerts rose from {ap['baseline']['true_positives']} "
      f"to {ap['recovery']['true_positives']} across those two windows.")


    new_page("III. TECHNICAL SOLUTIONS &amp; DESIGN  /  RESOURCES AND LIMITS", "API charges, review time and latency")
    p("Evidence recovery operates locally on archived reports with zero additional LLM calls. Table 8 "
      "separates measured model billing, observed human review time and local verification latency.")
    p("The June archive includes 11 reports from first attempts and 7 produced after retries; both "
      "publication paths evaluated the exact same saved reports.", "small")
    table(["Resource", "Recorded result", "Measurement scope"], [
        ["DeepSeek API charges", f"<b>CNY {money_short}</b> (exact: {money_exact}) across all three held-out windows; 0 extra calls for recovery.",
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
    p("Limitations and scope of evidence", "h2")
    p("The study covers one pool, three decision types and one report-generating model. Repeated runs "
      "within a window reuse the same event data. The three held-out windows test citation recovery. "
      "The routing strategies were evaluated on the two development events. A live trading study "
      "would need actual fills, gas costs and returns.")
    p("Future work", "h2")
    p("Freeze the routing policy and test it on new market events—including multiple independent "
      "non-alert windows to bound false-positive rates—then benchmark it side-by-side against an "
      "analyst's existing workflow, logging review minutes and release errors directly.")


    new_page("IV. TOKENOMICS AND INCENTIVES", "Intentional no-token design")

    p("The system issues no native token. Teams can run the verifier themselves or pay for a hosted "
      "service covering API and compute costs. The EvidenceRegistry provides optional evidence-hash "
      "anchoring. The proposed pilot measures the service's value in review minutes and incorrect releases.")
    new_page("V. SOURCE CODE", "Public repository and testing instructions")
    p("Public repository: " + link("https://github.com/lowcurry/5017-group-project",
      "https://github.com/lowcurry/5017-group-project") + ".", "body")

    p("The repository contains the archived inputs, verification code and replay results. "
      "Replay the saved reports locally with Python 3.10 or later.")
    p("&bull; <b>baseline/experiments/formal_v1/</b> contains the prompt benchmark and its results.<br/>"
      "&bull; <b>decision_cost/results/</b> contains routing costs, model timings and per-case outcomes.<br/>"
      "&bull; <b>audit/holdout_validation/</b> contains the paired experiments, billing and timing logs.", "small")
    p("<b>Testing and build instructions.</b> Run the command below from the repository root to reproduce "
      "both publication paths for all 54 holdout reports. The root <b>README.md</b> lists the other offline checks "
      "and shows how to compile, deploy and test EvidenceRegistry in a working copy of baseline/.")
    flow.append(Preformatted("python3 -B audit/holdout_validation/replay.py", STYLES["code"]))
    eight_page_cutoff = len(flow)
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
                          flow[:eight_page_cutoff], onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--edition", default="Technical Report | 27 November 2026")
    opts = parser.parse_args()
    build(opts.repo, opts.output or opts.repo / "MSBD5017_Final_Project_Report.pdf", opts.edition)
