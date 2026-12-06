# Build the final report

Run these commands from the GitHub repository root. In the local work directory, run them from `MSBD5017_Rebuild/` and use the output flag shown below.

```sh
python3 -m pip install -r report/requirements.txt
python3 report/build_report.py
```

The default output is `MSBD5017_Final_Project_Report.pdf` at the repository root. In the local work directory, write to the copy beside the presentation with `python3 report/build_report.py --output ../MSBD5017_Final_Project_Report.pdf`.
Use `--output /path/to/report.pdf` to build a separate copy. The build reads the
historical decision replay, recovery results, holdout summaries and four-model
archives. It runs offline. To export Figure 2 as SVG, pass
`--cost-chart report/model-comparison-cost.svg`. Regenerate the two updated
cohorts and their per-decision scores with:

```sh
mc=audit/model_comparison
python3 -B "$mc/score.py" --archive "$mc/results" --output /tmp/curve-original
python3 -B "$mc/current_results.py" --output /tmp/curve-current
python3 -B "$mc/report_delivery.py" --output /tmp/delivery-results.json
cmp report/delivery-results.json /tmp/delivery-results.json
```

The original scores cover DeepSeek and both Qwen models at the shared budget.
The updated scores cover Qwen Flash and GPT-6.2 Sol. The delivery script checks the
capture manifests and full schedule, scores the deterministic baseline, and
measures availability of both the peak and its paired quote. The replay routes
decisions using published claims and scores the outcome against the archived
references. The report builder
pairs the selected decision rows by window and case ID and checks their references.
See `NUMERICAL_CHECKLIST.md` for the archived inputs behind the headline numbers.

The market sources on page 2 are dated, linked observations. Later changes to the
public dashboards do not change the numbers in this edition.
