"""The Power BI generator builds a complete PBIP and its own checks pass."""
import json
import re

from powerbi import build_report


def test_build_writes_pbip(tmp_path):
    build_report.main(tmp_path)
    assert (tmp_path / "retail-ops.pbip").exists()
    pages = json.loads((tmp_path / "retail-ops.Report/definition/pages/pages.json").read_text())
    assert pages["pageOrder"] == ["sales", "inv", "sup", "cust"]
    tables = {p.stem for p in (tmp_path / "retail-ops.SemanticModel/definition/tables").glob("*.tmdl")}
    assert {"fct_order_lines", "customer_scores", "_Measures"} <= tables


def test_model_reads_marts_only(tmp_path):
    build_report.main(tmp_path)
    for f in (tmp_path / "retail-ops.SemanticModel/definition/tables").glob("*.tmdl"):
        if f.stem == "_Measures":
            continue
        datasets = re.findall(r'Name = "(\w+)", Kind = "Schema"', f.read_text())
        assert datasets in (["marts"], ["ml"]), (f.stem, datasets)
