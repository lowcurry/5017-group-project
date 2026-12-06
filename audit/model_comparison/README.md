# Model comparison on frozen holdouts

## Original three-model run

DeepSeek Flash ran on its official API. Qwen 3.8 Flash and Qwen 3.8 Max ran on Alibaba Cloud Model Studio in Beijing. All three used the same submission format, frozen tasks, evidence, G/E instructions, allowed tools, case schedule and verification rules. Thinking was disabled.

Each model ran three tasks under G and E, repeated three times per prompt in each of three held-out windows. Each cohort had 54 scheduled reports, 144 answerable claim slots and 54 downstream decisions. Runs within a window share evidence. Two reviewers verified the reference items. The scorer independently recomputes claims, checks reviewed decision labels and applies the same dual-source, arithmetic, citation recovery and publication checks.

## Reproduce the tables and chart offline

Run from the repository root. Scoring requires Python 3.10 or later. The report requirements install the chart renderer.

```sh
archive=audit/model_comparison/results
replay=$(mktemp -d)
python3 -B audit/model_comparison/score.py --archive "$archive" --output "$replay"
diff -u "$archive/summary.json" "$replay/summary.json"
python3 -m pip install -r report/requirements.txt
python3 -B audit/model_comparison/chart.py "$replay/summary.json" "$replay/cost-cny.svg"
```

The archive contains the manifest, raw reports, a request ledger, and scores by window, prompt, decision and quote. Three Qwen 3.8 Flash reports reached the input budget and count in the scheduled denominators. Their missing decisions count as referrals.

## Repeat live inference

Expose your own `DEEPSEEK_API_KEY` and `DASHSCOPE_API_KEY` in the shell. Set `DASHSCOPE_BASE_URL` to `https://<workspace-id>.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`. The capture uses paid credentials, writes to a fresh directory and makes no implicit retries.

```sh
capture=$(mktemp -d)
python3 -B audit/model_comparison/run.py --output "$capture/capture"   --live deepseek-flash --live qwen3.8-flash --live qwen3.8-max
```

The optional `--protocol structured` argument can run the Qwen 3.8 models with a shared JSON Schema for actions and report submission. The archived three-model comparison uses the default interface.

## Cost basis (CNY)

The API cost estimate prices provider-reported cached input, uncached input and output at the rates recorded in `cost_basis.json`. The December experiment has no reconciled itemized charges. The historical DeepSeek receipt belongs to the November holdout experiment.

HKD 125/hour converts to CNY 106.995/hour at the 4 December 2026 central parity of CNY 0.85596 per HKD. Two prior June reviews totaled 906 seconds, valued at CNY 26.93. Their mean of 453 seconds gives CNY 13.46 per additional referral in the comparison. The total estimates API and review expenses. It excludes the cost of decision errors and frozen data acquisition.

## BeeHears GPT-6.2 Sol experiment

The BeeHears run uses streaming Responses and the same JSON action, report
and verification rules as the three archived cohorts. It requests low reasoning,
which is recorded in the manifest. The earlier three models ran with thinking
disabled. Independent replay uses the same frozen questions, evidence and reviewed
decision labels for all four cohorts.

Load `BEEHEARS_API_KEY` from the private local configuration. Use a key scoped to
`gpt-6.2-sol` and the BeeHears GPT - Codex group. Keep the key outside tracked files.
From the local project checkout, load the private file beside the checkout:

```sh
set -a
. ../.env.local
set +a
capture=$(mktemp -d)/capture
python3 -B audit/model_comparison/beehears_experiment.py --output "$capture"
```

The first six runs span all three windows and task types and both prompts. They
count toward the full 54 reports if the pilot completes at least four valid
submissions, returns known usage and projects within the spending ceiling.
Record counts, publication scores, decisions and provider usage in the archive.
The default client-side ceiling is 0.85 BeeHears credits at the standard 0.1×
prices. Unknown usage stops dispatch. The account-side cap also applies. The input reservation includes a margin for
the provider-added prompt prefix observed in a connectivity check.

The capture writes `pilot.json` and `experiment-budget.json`. A complete capture
can be replayed with `score.py --archive "$capture" --output "$capture/replay"`.
The API amount in `experiment-budget.json` estimates platform credits from the
token ledger. Currency fields for BeeHears stay blank until a bill and its
renminbi conversion are verified.

The 5 December 2026 capture is in [beehears_results/](beehears_results/).
It includes 54 scheduled reports, of which 51 submitted successfully. The
other three were H01 tasks that reached the prepaid input budget. All 135
correct answers were reproducible and released. All 54 downstream decisions
were correct and automatic. The manifest records the requested low reasoning
setting. BeeHears reported zero reasoning tokens in the formal ledger.
See [experiment-overview.json](beehears_results/experiment-overview.json) for
usage, per-model comparisons and the observed account charge.

### Supplemental runs with higher input budget

Three GPT-6.2 Sol H01 reports that stopped at the 48,000-input-token
cap were captured again with 56,000 input and 68,000 total tokens. The
other settings and the reviewed cases stayed fixed. The supplemental
runs completed 3/3 reports and released 9/9 correct claims. Each took
four calls and fit the original input cap on the observed call sequences.
See [the separate results](beehears_budget_supplement/summary.json).
The original 51/54 result remains the same-budget comparison.

To repeat the supplement with the private BeeHears environment loaded:

```sh
output=$(mktemp -d)/supplement
python3 -B audit/model_comparison/beehears_budget_supplement.py \
  --archive audit/model_comparison/beehears_results --output "$output"
```

## Two-model retest at a 64,000-input-token cap

The [paired budget retest](budget_retest_64000/overview.json) records new
54-report cohorts for Qwen 3.8 Flash and GPT-6.2 Sol. Both used 64,000
input tokens and 76,000 total tokens per report, with the same 12,000
output tokens, 2,048 output tokens per request and 10 calls as before.
Frozen cases, prompts and offline scoring were shared with the original
48,000-input-token run. Qwen used thinking disabled, and the GPT requests
specified low reasoning as in its original run.

The archive records each report, requests and paired outcomes. The Qwen
archive preserves the capture driver revision recorded in its manifest. GPT transport
failures are retained separately from scored reports. The runner may retry a
case once after a transport failure. It carries forward previously captured
cases and reserves credits for any unknown usage. The original cohorts and
the earlier three-case supplement remain available.

To capture a fresh retest after loading the private environment:

```sh
output=$(mktemp -d)
python3 -B audit/model_comparison/budget_retest.py --model qwen3.8-flash \
  --input-tokens 64000 --output "$output/qwen"
python3 -B audit/model_comparison/budget_retest.py --model gpt-6.2-sol \
  --input-tokens 64000 --output "$output/gpt"
```

To continue a stopped GPT capture, pass `--continue-from` with its archived
directory and choose a fresh output directory. To verify either complete
cohort offline, use `score.py --archive <model-directory> --output <new-directory>`.

| Model | Completed reports, original → retest | Correct releases | Referrals | Wrong automatic decisions |
| --- | ---: | ---: | ---: | ---: |
| Qwen 3.8 Flash | 51/54 → 54/54 | 112 → 108 | 10 → 13 | 0 → 0 |
| GPT-6.2 Sol | 51/54 → 48/54 | 135 → 117 | 0 → 9 | 0 → 0 |

Neither cohort had an input budget stop at 64,000 tokens. One completed
Qwen report used or reserved more than 48,000 input tokens on its
observed path. The three previously incomplete Qwen reports completed
within the original input cap on their new paths. The GPT failures
consisted of five provider-reported violations of the 2,048 per-call
output cap and one interrupted report with unknown usage. The retest
therefore measures both a fresh capture and an increase in input
headroom.

### Targeted GPT output-cap retest

The [6 December supplement](beehears_output_retest_6144/summary.json)
replays the five reports that previously exceeded 2,048 output tokens per
request. It uses a 6,144-token request output cap, a 24,000-token cumulative
report output budget, and the 64,000-token input cap. The cumulative total
is 88,000 tokens. All 20 requests stayed within the new output limit. Two
reports completed and correctly released five claims. Two reports exhausted
submission repair, and one exceeded the client's input reservation.
See [diagnostics and BeeHears billing](beehears_output_retest_6144/diagnostics.json).
The supplement has its own denominator and does not replace the 54-report
cohort.

With the private BeeHears environment loaded, run the supplement using:

```sh
output=$(mktemp -d)/gpt-output
python3 -B audit/model_comparison/budget_retest.py --model gpt-6.2-sol \
  --input-tokens 64000 --output-tokens 24000 --per-call-output 6144 \
  --retry-output-from audit/model_comparison/budget_retest_64000/gpt-6.2-sol \
  --workers 2 --output "$output"
```

### Repairs for submission validation and input reservations

The [three-case repair](beehears_failure_retest/summary.json) runs the two
submission failures with a direct report object and the input-reservation
failure with an extra 4,096 tokens reserved per request. It uses the same
frozen cases and the prior 64,000 input, 24,000 output and 6,144
per-request output caps. The increased input reserve applies only to the
legacy-format input test.

The direct report adapter sends the shared action schema in the Responses
format. Local validation checks task and claim IDs, field types, required
slots and slot uniqueness. The capture records validation errors separately
and passes completed reports to the existing independent verifier.

With the BeeHears environment loaded, and after confirming schema support
on the intended route, repeat the diagnostic with:

```sh
output=$(mktemp -d)/gpt-report-repair
python3 -B audit/model_comparison/beehears_failure_retest.py \
  --archive audit/model_comparison/beehears_output_retest_6144 \
  --use-schema --output "$output"
```

All three reports completed on this capture. Seven of nine answerable
claims were released correctly. Both schema requests required one
format repair. The input-reservation example completed with the larger
reserve, and the provider reported a lower first-call input count on
the rerun. See the [per-case diagnostics](beehears_failure_retest/diagnostics.json).

## Current Qwen 3.8 Flash and GPT-6.2 Sol statistics

The [current summary](current_results/summary.json) uses the full Qwen 64k
rerun and a completed GPT cohort. The GPT cohort retains 48 completed
reports from the 64k rerun and uses six successful supplements for the
remaining cases. Its last case, June H02_E_2, [passed all three
answerable claims](beehears_transport_retest/summary.json). Its five
requests cost 0.003534 BeeHears credits.

Qwen's API cost uses the list price and observed token usage. BeeHears
debited 0.216902 credits for the GPT rerun and follow-up requests. The
[wallet-linked voucher quote](beehears_wallet_quote.json) offered 20 credits
for CNY 21.10, including the payment fee. At CNY 1.055 per credit, the
campaign debit converts to CNY 0.228832. The 54 selected GPT reports
cost an estimated CNY 0.174361 in API use, or CNY 27.10 with estimated
review labor. The [final report](../../MSBD5017_Final_Project_Report.pdf)
uses the selected reports for its four-model cost table. Rebuild the
score tables from the saved reports with:

```sh
replay=$(mktemp -d)
python3 -B audit/model_comparison/current_results.py --output "$replay"
diff -u audit/model_comparison/current_results/summary.json "$replay/summary.json"
python3 -B audit/model_comparison/chart.py "$replay/summary.json" "$replay/review-cost.svg" --review-only
```
