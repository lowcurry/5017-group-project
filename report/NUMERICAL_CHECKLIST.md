# MSBD5017 report numerical checks

This checklist covers the revised 10-page final report. The experimental archives originate from GitHub commit `e6a23a99bb8ff2ce788e133757e80ec01d4bca01`.
All paths below are relative to that repository.

| Report location | Verified result | Archive |
|---|---|---|
| Pages 1, 3 and 7 | The direction-error case reported a fall in nominal USDC share. The frozen endpoints show an increase of **18.42 percentage points**. Original replay, **36** scheduled decisions. Counts for correct automatic, wrong automatic and referred cases were **34 / 1 / 1** for raw reports and **26 / 0 / 10** with V2 publication. Eight of the nine additional referrals would have been correct. Recovery reduced referrals from **10 to 2** on the same cases. | `baseline/audit/decision_replay_20261112/results.json`, `audit/evidence_recovery/results/recovery_summary.json` |
| Pages 1 and 4 | Scheduled correct and reproducible coverage: G **34/48**, E **43/48**. G completed **16/18** scheduled reports and E **18/18**. Among completed pairs, both groups had **40/43** correct answers. The reproducible counts were **34/43** for G and **39/43** for E. One template pass reproduced **16/16** answerable slots and marked **2/2** unanswerable slots correctly. | `baseline/experiments/formal_v1/result_summary.json`, `baseline/audit/FORMAL_SENSITIVITY.md` |
| Page 7 | June example H02_G_1: added **24** missing IDs to complete the **25** required IDs for the **09:00 UTC** sampled peak and restored the **10:00 UTC** quote of **1.002886 USDT/USDC** (rounded). The follow-up action switched from referral to the correct hour. | `audit/holdout_validation/2023-06-15/recovery-trace.json`, `decisions.csv` |
| Pages 1 and 6 | **36** historical decisions; fixed rule and logistic regression each **0.65** scenario units per decision; both neural variants **1.18**. The two training folds contain **1 error in 18 cases** and **0 in 17**. With a proposed no-alert and 5% assumed error risk, expected direct loss is **10 units** and expected verification cost is **3.45 units**. | `decision_cost/results/policy-summary.csv`, `decision_cost/results/timing.json`, `decision_cost/scenario.json` |
| Page 7 | Historical recovery restored **12** correct claims. The **90** fault cases include **56** non-clean cases and **34** clean controls. **0** false accepts. | `audit/evidence_recovery/results/recovery_summary.json` |
| Pages 1 and 7 | **54** paired holdout decisions; referrals **12 to 3**, correctly published claims **120 to 132**, observed errors among automatic outcomes **0/42 to 0/51**. | `audit/holdout_validation/<date>/decisions.csv`, `published-claims.csv` and `summary.json` |
| Page 7 | False alerts **0/6** in both paths with zero negative referrals. All reference negatives came from repeated runs in June. October and January had no reference negatives, so their rates are undefined. | `audit/holdout_validation/alert-metrics.json` |
| Page 8 | **CNY 0.34073796** billed for three holdouts; **15 min 06 s** across two June reviews; median added wall time **3.82 ms** and **3.81 ms** per report in the newer windows. These measurements are reported separately. | `audit/holdout_validation/billing-reconciliation.json`, `human-timing-observed.json`, `timing-summary.json` |
| Page 2 | On 27 November 2026 the Morpho dashboard displayed 41 curators. Five distinct names had visible USDC or USDT vaults: Steakhouse Financial, Gauntlet, Sentora, Galaxy Curation and Keyrock. This is an initial screen of an adjacent market, with demand for the prototype unmeasured. | [Morpho Curation](https://data.morpho.org/curation), [Morpho Vaults](https://app.morpho.org/vaults) |

## Checks performed

- Matched the headline numbers to the stored evidence. The October proposal describes the initial design. The historical replay records the first measured system after the written proposal feedback.
- Replayed both publication paths for all 54 holdout reports and reproduced the archived alert metrics exactly.
- Rebuilt the historical evidence recovery outputs and compared them byte for byte with the archive.
- Checked all 10 pages, Figure 1 and Tables 1 to 8. The revision preserves their page assignments and graphic coordinates. ReportLab 4.4.9 reproduces the revised PDF byte for byte.
- The repository README lists the offline replay and verification commands.

## Build the report

From the repository root, install the pinned ReportLab version and run the report builder.

```sh
python3 -m pip install -r report/requirements.txt
python3 report/build_report.py
```
