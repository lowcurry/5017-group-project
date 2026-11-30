# Build the final report

Run these commands from the GitHub repository root. In the local work directory, run them from `MSBD5017_Rebuild/` and use the output flag shown below.

```sh
python3 -m pip install -r report/requirements.txt
python3 report/build_report.py
```

The default output is `MSBD5017_Final_Project_Report.pdf` at the repository root. In the local work directory, write to the copy beside the presentation with `python3 report/build_report.py --output ../MSBD5017_Final_Project_Report.pdf`.
Use `--output /path/to/report.pdf` to build a separate copy. The build reads the
checked-in historical decision replay, recovery results and holdout summaries and
requires no model credentials or network access. See `NUMERICAL_CHECKLIST.md`
for the archived inputs behind the report’s headline numbers.

The market sources on page 2 are dated, linked observations. Later changes to the
public dashboards do not change the numbers in this edition.
