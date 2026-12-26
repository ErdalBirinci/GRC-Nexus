from app.modules.reporting.exports import _csv_cell
from app.modules.reporting.shared import _percent


def test_reporting_percentage_handles_empty_denominator() -> None:
    assert _percent(1, 2) == 50.0
    assert _percent(0, 1) == 0.0
    assert _percent(0, 0) is None
    assert _percent(1, 3) == 33.3


def test_reporting_csv_cell_neutralizes_formula_prefixes_and_control_characters() -> None:
    assert _csv_cell("Synthetic title") == "Synthetic title"
    assert _csv_cell(None) == ""
    for value in (
        "=SUM(A1)",
        "+1",
        "-1",
        "@cmd",
        " =1+1",
        "\t=1+1",
        "\r=1+1",
        "\n@cmd",
    ):
        assert _csv_cell(value) == f"'{value}"
