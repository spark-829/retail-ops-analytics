"""Build analysis/customer_rfm_churn.ipynb from the cells below, then execute it.

Usage: python -m analysis.build_notebook   (then: jupyter nbconvert --execute --inplace ...)
Keeping the notebook source here makes diffs readable in review.
"""
from pathlib import Path

import nbformat as nbf

CELLS = [
    ("md", """# Customer RFM segments and 90-day churn model

**Data:** the real UCI Online Retail II orders (Dec 2009 to Dec 2011), read from the dbt mart
`marts.fct_order_lines` (product lines only, customers with an ID). Personal portfolio project.

**Question:** which customers are likely to place no order in the next 90 days, and does a model
beat a simple recency rule at spotting them?

**Method**
- Features come only from orders on or before a cutoff date; the label is *no purchase in the next 90 days*.
- The split is by time, not random: train at cutoff **2011-06-11**, test at cutoff **2011-09-10**.
- Baselines: always predicting the majority class, and a one-feature rule (days since last order)."""),
    ("code", """import os, sys
sys.path.insert(0, os.path.abspath('..')) if os.path.basename(os.getcwd()) == 'analysis' else None
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from sklearn.inspection import permutation_importance
from analysis import churn
from analysis.warehouse import read_sql, target

lines = read_sql(churn.ORDERS_SQL)
lines['invoice_date'] = pd.to_datetime(lines['invoice_date'])
lines['line_amount_gbp'] = lines['line_amount_gbp'].astype(float)
print('warehouse target:', target())
print(f"{len(lines):,} product lines, {lines.customer_id.nunique():,} customers, "
      f"{lines.invoice_date.min():%Y-%m-%d} to {lines.invoice_date.max():%Y-%m-%d}")"""),
    ("code", """X_train, y_train = churn.dataset(lines, churn.TRAIN_CUTOFF)
X_test, y_test = churn.dataset(lines, churn.TEST_CUTOFF)
pd.DataFrame({
    'cutoff': [churn.TRAIN_CUTOFF, churn.TEST_CUTOFF],
    'customers': [len(X_train), len(X_test)],
    'churn_rate': [y_train.mean().round(3), y_test.mean().round(3)],
}, index=['train', 'test'])"""),
    ("md", "## Baselines and models (scored on the test cutoff)"),
    ("code", """rows = {}
rows['majority class'] = churn.evaluate(y_test, np.full(len(y_test), y_train.mean()))
# recency rule: probability rises with days since last order, scaled to 0..1
rec = X_test['recency_days'] / X_test['recency_days'].max()
rows['recency rule'] = churn.evaluate(y_test, rec.values, threshold=90 / X_test['recency_days'].max())
fitted = {}
for name, model in churn.models().items():
    model.fit(churn.transform(X_train), y_train)
    fitted[name] = model
    rows[name] = churn.evaluate(y_test, model.predict_proba(churn.transform(X_test))[:, 1])
results = pd.DataFrame(rows).T.round(3)
results"""),
    ("md", """Reading the table: ROC-AUC and PR-AUC rank customers (0.5 = random for ROC-AUC; PR-AUC's floor
is the churn rate). Precision and recall use a 0.5 threshold (the recency rule uses 90 days).
Brier score is the mean squared error of the probabilities (lower is better)."""),
    ("code", """best = fitted['gradient_boosting']
p = best.predict_proba(churn.transform(X_test))[:, 1]
fig, axes = plt.subplots(1, 2, figsize=(11, 4))
bins = pd.cut(p, np.linspace(0, 1, 11))
cal = pd.DataFrame({'p': p, 'y': y_test.values}).groupby(bins, observed=True).mean()
axes[0].plot([0, 1], [0, 1], ls='--', c='grey'); axes[0].plot(cal.p, cal.y, marker='o')
axes[0].set(title='Calibration (test)', xlabel='predicted churn probability', ylabel='observed churn rate')
imp = permutation_importance(best, churn.transform(X_test), y_test, scoring='roc_auc', n_repeats=5, random_state=0)
order = np.argsort(imp.importances_mean)
axes[1].barh(np.array(churn.FEATURES)[order], imp.importances_mean[order])
axes[1].set(title='Permutation importance (drop in ROC-AUC)')
plt.tight_layout(); plt.show()"""),
    ("md", "## RFM segments at the last data date (2011-12-09)"),
    ("code", """seg = churn.rfm(lines)
summary = seg.groupby('rfm_segment').agg(customers=('frequency', 'size'),
                                         median_recency_days=('recency_days', 'median'),
                                         median_orders=('frequency', 'median'),
                                         revenue_gbp=('monetary_gbp', 'sum'))
summary['revenue_share'] = (summary.revenue_gbp / summary.revenue_gbp.sum()).round(3)
summary.sort_values('revenue_gbp', ascending=False).round(1)"""),
    ("md", """## What this model can and can't do

- **It ranks customers; it doesn't explain why they leave.** The features are order history only:
  no marketing contact, prices seen, complaints or delivery experience.
- **One test period.** The test window (Sep to Dec 2011) holds the Christmas peak, while the
  training window (Jun to Sep) doesn't. Scores for other seasons may be off.
- **"Churn" here is a 90-day gap.** Wholesale buyers who order twice a year look churned when they
  aren't. A business would set the horizon per customer type.
- **Customers without an ID (guest checkouts) are excluded**, so these numbers cover registered
  customers only.
- **The live scores aren't validated.** Scores written at 2011-12-09 predict a period the dataset
  doesn't contain.
- The daily job (`analysis/score_customers.py`) writes `ml.customer_scores` for the Power BI
  Customers page."""),
]


def build(path: Path) -> None:
    nb = nbf.v4.new_notebook()
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    nb.cells = [nbf.v4.new_markdown_cell(src) if kind == "md" else nbf.v4.new_code_cell(src)
                for kind, src in CELLS]
    for i, cell in enumerate(nb.cells):  # fixed ids keep notebook diffs to real changes
        cell["id"] = f"cell-{i:02d}"
    nbf.write(nb, path)


if __name__ == "__main__":
    out = Path(__file__).with_name("customer_rfm_churn.ipynb")
    build(out)
    print(f"wrote {out}")
