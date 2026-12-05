"""Daily job: write RFM segments and churn probabilities to ml.customer_scores.

Usage: python -m analysis.score_customers   (DBT_TARGET=prod for BigQuery)
"""
from __future__ import annotations

import logging

import pandas as pd

from analysis import churn
from analysis.warehouse import read_sql, write_table

log = logging.getLogger("score")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    lines = read_sql(churn.ORDERS_SQL)
    lines["invoice_date"] = pd.to_datetime(lines["invoice_date"])
    lines["line_amount_gbp"] = lines["line_amount_gbp"].astype(float)
    as_of = min(lines["invoice_date"].max().date(), churn.DATA_END)

    X, y = churn.dataset(lines, churn.TEST_CUTOFF)
    model = churn.models()["gradient_boosting"].fit(churn.transform(X), y)
    now = churn.features(lines, as_of)
    scores = churn.rfm(lines, as_of)
    scores["churn_probability_90d"] = pd.Series(
        model.predict_proba(churn.transform(now))[:, 1], index=now.index).reindex(scores.index).round(4)
    scores["scored_as_of"] = pd.Timestamp(as_of).date()
    scores["model"] = "gradient_boosting, trained at cutoff " + churn.TEST_CUTOFF.isoformat()
    scores = scores.reset_index(names="customer_id")

    assert scores["customer_id"].is_unique, "duplicate customer_id"
    assert scores["churn_probability_90d"].between(0, 1).all(), "probability out of range"
    write_table(scores, "ml", "customer_scores")
    log.info("wrote ml.customer_scores rows=%d as_of=%s", len(scores), as_of)
    log.info("segments: %s", scores["rfm_segment"].value_counts().to_dict())


if __name__ == "__main__":
    main()
