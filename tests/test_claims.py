import dataclasses
import json
import shutil
from pathlib import Path

import pytest

from veriquant.claims import (
    RULES,
    Claim,
    Finding,
    Label,
    Mistake,
    Truth,
    build,
    causes_table,
    compare,
    flag_precision,
    groups,
    pick_for_hand_check,
    precision_table,
    read_claims,
    read_labels,
    rounds_to,
    score,
    score_today,
    scores_table,
    sheet,
    write_jsonl,
    write_number,
)
from veriquant.cli import main
from veriquant.data import DEV, Example, Gold, load_examples, load_gold

FIXTURE = Path(__file__).parent / "fixtures" / "mini_finqa.json"
RESULTS = Path(__file__).parent.parent / "results" / "claims"
needs_dev = pytest.mark.skipif(not DEV.path.exists(), reason="run `veriquant data` first")

INCOME = (
    ("( in millions )", "2019", "2018", "2017"),
    ("revenue", "$ 1,200", "$ 1,000", "$ 700"),
    ("net loss", "$ -300 ( 300 )", "$ -200 ( 200 )", "$ -150 ( 150 )"),
)


def claims_for(program: str, answer: float | str, table=INCOME, question: str = "how much?"):
    """Build from one question. Returns the true value, {mistake: false value} and counts."""
    example = Example("A/2019/page_1.pdf-1", (), (), table, question)
    claims, labels, counts = build([example], {example.id: Gold(example.id, program, answer)})
    values = {claim.id: claim.value for claim in claims}
    true = [values[label.id] for label in labels if label.truth is Truth.TRUE]
    false = {label.mistake: values[label.id] for label in labels if label.truth is Truth.FALSE}
    return true, false, counts


# --- the strict rule ----------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "written", "expected"),
    [
        (0.05354, "0.0535", True),
        (0.05354, "0.054", True),
        (0.05354, "0.053", False),
        (0.054, "5.4%", True),
        (0.054, "5.40%", True),
        (0.0546, "5.4%", False),
        (5.4, "5.4%", False),  # no 100x allowance
        (0.054, "5.4", False),
        (94.4, "94", True),
        (94.4, "94.0", False),  # more digits shown, more precision claimed
        (1234.5, "1235", True),  # halfway may round either way
        (1234.5, "1234", True),
        (-3.2, "3.2", False),
        (-3.2, "-3.2", True),
        (float("nan"), "0", False),
        (float("inf"), "0", False),
        ("yes", "yes", True),
        ("yes", "1", False),
        (1.0, "yes", False),
    ],
)
def test_rounds_to(value: float | str, written: str, expected: bool) -> None:
    assert rounds_to(value, written) is expected


@pytest.mark.parametrize(
    ("value", "text"),
    [(94.0, "94"), (1200.0, "1200"), (0.053561, "0.05356"), (-0.5, "-0.5"), (-0.000001, "0")],
)
def test_write_number(value: float, text: str) -> None:
    assert write_number(value) == text


# --- wrong cells --------------------------------------------------------------


def test_wrong_row_and_wrong_year() -> None:
    true, false, counts = claims_for("subtract(1200, 700)", 500.0)
    assert true == ["500"]
    # 1200 can only become 1000, and 700 only 1000: every other neighbour is a heading.
    assert false[Mistake.WRONG_YEAR] in {"300", "200"}
    assert false[Mistake.WRONG_ROW] in {"-1000", "1350"}
    assert set(false) == {Mistake.WRONG_ROW, Mistake.WRONG_YEAR}
    assert counts["questions"] == 1


def test_a_number_is_misread_everywhere_it_is_used() -> None:
    table = (("", "2019", "2018"), ("sales", "120", "100"), ("costs", "90", "80"))
    _, false, _ = claims_for("subtract(120, 100), divide(#0, 100)", 0.2, table)
    # Either (90 - 100) / 100 or (120 - 80) / 80, never (120 - 100) / 80.
    assert false[Mistake.WRONG_ROW] in {"-0.1", "0.5"}


def test_a_swap_never_compares_a_figure_with_itself() -> None:
    table = (("", "2019", "2018"), ("sales", "120", "100"))
    _, false, counts = claims_for("subtract(120, 100)", 20.0, table)
    assert false == {}
    assert counts["column"]["skipped"] == {"no_usable_neighbour": 1}


@pytest.mark.parametrize(
    ("headings", "mistake"),
    [
        (("2019", "2018"), Mistake.WRONG_YEAR),
        (("december 31 , 2019", "december 31 , 2018"), Mistake.WRONG_YEAR),
        (("12/28/2019", "12/29/2018"), Mistake.WRONG_YEAR),
        (("year ended dec . 312019", "year ended dec . 312018"), Mistake.WRONG_YEAR),
        (("2019", "total"), Mistake.WRONG_COLUMN),
        (("2019 high", "2019 low"), Mistake.WRONG_COLUMN),
        (("loans 2019", "deposits 2018"), Mistake.WRONG_COLUMN),
        (("january 1 2019", "december 31 2019"), Mistake.WRONG_COLUMN),
    ],
)
def test_wrong_year_needs_two_year_headings(headings: tuple, mistake: Mistake) -> None:
    table = (("", *headings), ("sales", "120", "100"))
    _, false, _ = claims_for("divide(120, const_2)", 60.0, table)
    assert false == {mistake: "50"}


def test_brackets_keep_the_sign_the_program_chose() -> None:
    table = (("", "2019", "2018"), ("net loss", "$ -300 ( 300 )", "$ -200 ( 200 )"))
    assert claims_for("add(-300, const_10)", -290.0, table)[1] == {Mistake.WRONG_YEAR: "-190"}
    assert claims_for("add(300, const_10)", 310.0, table)[1] == {Mistake.WRONG_YEAR: "210"}


def test_percentages_match_with_or_without_the_sign() -> None:
    table = (("", "2019", "2018"), ("rate", "8.5% ( 8.5 % )", "6.25% ( 6.25 % )"))
    assert claims_for("multiply(200, 8.5%)", 17.0, table)[1] == {Mistake.WRONG_YEAR: "12.5"}
    assert claims_for("multiply(200, 8.5)", 1700.0, table)[1] == {Mistake.WRONG_YEAR: "1250"}


def test_a_percentage_is_not_swapped_with_an_amount() -> None:
    table = (("", "2019"), ("margin", "$ 500"), ("margin rate", "27.5% ( 27.5 % )"))
    _, false, counts = claims_for("subtract(27.5, const_10)", 17.5, table)
    assert false == {}
    assert counts["row"]["skipped"] == {"no_usable_neighbour": 1}


def test_repeated_row_names_are_not_a_clear_mistake() -> None:
    table = (("", "2019"), ("total", "120"), ("Total ", "100"), ("other", "70"))
    assert claims_for("divide(120, const_2)", 60.0, table)[1] == {}
    # The second total still has a neighbour with a name of its own.
    assert claims_for("divide(100, const_2)", 50.0, table)[1] == {Mistake.WRONG_ROW: "35"}


@pytest.mark.parametrize("cell", ["", "n/a", "2014", "2013", "( 5 )"])
def test_empty_cells_and_dashes_are_not_figures(cell: str) -> None:
    table = (("", "2019", "2018"), ("sales", "120", cell))
    assert claims_for("divide(120, const_2)", 60.0, table)[1] == {}


def test_short_rows_are_safe() -> None:
    table = (("", "2019", "2018"), ("sales", "120"), ("costs",), ())
    assert claims_for("divide(120, const_2)", 60.0, table)[1] == {}


@pytest.mark.parametrize(
    ("program", "answer", "reason"),
    [
        ("greater(1200, 1000)", "yes", "yes_no_answer"),
        ("table_average(revenue, none)", 966.66667, "program_has_no_numbers"),
        ("divide(55, 5)", 11.0, "number_not_in_table"),
    ],
)
def test_skipped_questions_are_counted(program: str, answer: float | str, reason: str) -> None:
    true, false, counts = claims_for(program, answer)
    assert false == {}
    assert len(true) == (reason != "yes_no_answer")
    assert counts["row"]["skipped"] == counts["column"]["skipped"] == {reason: 1}


def test_a_number_in_two_cells_is_skipped() -> None:
    table = (("", "2019", "2018"), ("sales", "120", "100"), ("orders", "120", "90"))
    _, false, counts = claims_for("divide(120, const_2)", 60.0, table)
    assert false == {}
    assert counts["row"]["skipped"] == {"number_repeated_in_table": 1}


@pytest.mark.parametrize("near", ["1205", "120000", "-1200 ( 1200 )"])
def test_a_false_claim_that_could_be_defended_is_dropped(near: str) -> None:
    table = (("", "2019", "2018"), ("sales", "1200", near))
    _, false, counts = claims_for("multiply(1200, const_1)", 1200.0, table)
    assert false == {}
    assert sum(counts["column"]["skipped"].values()) == 1


# --- the claims and their labels ----------------------------------------------


def test_a_claim_says_nothing_about_its_label() -> None:
    assert [field.name for field in dataclasses.fields(Claim)] == [
        "id",
        "source",
        "measure",
        "value",
    ]
    claims, labels, _ = build(load_examples(FIXTURE), load_gold(FIXTURE))
    assert [claim.id for claim in claims] == [label.id for label in labels]
    assert [claim.id for claim in claims] == sorted(claim.id for claim in claims)
    assert "LEAK_SENTINEL" not in repr((claims, labels))
    # What a lookup may see is the question as FinQA asks it, without the claimed value.
    questions = {example.id: example.question for example in load_examples(FIXTURE)}
    assert all(claim.measure == questions[claim.source] for claim in claims)


def test_every_question_is_counted_once_per_kind() -> None:
    examples = load_examples(FIXTURE)
    _, _, counts = build(examples, load_gold(FIXTURE))
    for kind in ("true", "row", "column"):
        assert counts[kind]["claims"] + sum(counts[kind]["skipped"].values()) == len(examples)


def test_the_order_of_the_questions_does_not_matter() -> None:
    examples, gold = load_examples(FIXTURE), load_gold(FIXTURE)
    assert build(examples, gold) == build(examples[::-1], gold)


def test_claims_and_labels_survive_a_file(tmp_path: Path) -> None:
    claims = [Claim("a", "memo.md", "net margin in 2019", "5.4%")]
    labels = [
        Label("a", Truth.FALSE, Mistake.WRONG_YEAR, "6.1%", "used 2018"),
        Label("b", Truth.UNCLEAR),
    ]
    write_jsonl(tmp_path / "new" / "claims.jsonl", claims)
    write_jsonl(tmp_path / "labels.jsonl", labels)
    assert read_claims(tmp_path / "new" / "claims.jsonl") == claims
    assert read_labels(tmp_path / "labels.jsonl") == labels


# --- the saved test set -------------------------------------------------------


@pytest.mark.dataset
@needs_dev
def test_the_saved_claims_can_be_rebuilt(tmp_path: Path) -> None:
    assert main(["claims", "build", "--out", str(tmp_path)]) == 0
    for name in ("claims.jsonl", "labels.jsonl", "counts.json"):
        assert (tmp_path / name).read_bytes() == (RESULTS / name).read_bytes(), name


# --- the hand-check sheet -----------------------------------------------------


def test_the_pick_is_balanced_and_never_repeats_a_question() -> None:
    claims = [Claim(f"{kind}{n}", f"q{n}", "?", "1") for n in range(30) for kind in "tf"]
    labels = [Label(c.id, Truth.TRUE if c.id[0] == "t" else Truth.FALSE) for c in claims]
    picked = pick_for_hand_check(claims, labels, each=10)
    assert sorted(claim.id[0] for claim in picked) == ["f"] * 10 + ["t"] * 10
    assert len({claim.source for claim in picked}) == 20
    assert pick_for_hand_check(claims[::-1], labels, each=10) == picked
    with pytest.raises(ValueError, match="not enough claims"):
        pick_for_hand_check(claims, labels, each=16)


def test_the_sheet_shows_the_source_and_no_label() -> None:
    examples = load_examples(FIXTURE)
    claims, _, _ = build(examples, load_gold(FIXTURE))
    text, items = sheet(claims, examples)
    assert len(items) == len(claims)
    assert set(items[0]) == {"number", "id", "question", "claimed_answer", "table", "text"}
    assert "| revenue | $ 120 | $ 100 |" in text
    assert "revenue grew during the year ." in text
    assert "wrong_" not in text


# --- scoring ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "written", "rule", "finding"),
    [
        (0.0535, "0.0535", "strict", "proven"),
        (5.35, "0.0535", "loose", "proven"),  # 100x, in a question about a percentage
        (5.35, "0.0535", "strict", "wrong"),
        (100.5, "100", "loose", "proven"),
        (100.6, "100", "strict", "wrong"),
        (None, "100", "loose", "cant_prove"),
        ("yes", "100", "loose", "cant_prove"),
        (1.0, "yes", "strict", "cant_prove"),
        ("no", "yes", "strict", "wrong"),
    ],
)
def test_compare(value: float | str | None, written: str, rule: str, finding: str) -> None:
    claim = Claim("a", "q", "what percent?", written)
    assert compare(value, claim, RULES[rule]) == finding


def test_scores_keep_each_kind_of_claim_apart() -> None:
    claims = [
        Claim(i, q, "?", "1") for i, q in (("a", "q1"), ("b", "q1"), ("c", "q2"), ("d", "q3"))
    ]
    labels = [
        Label("a", Truth.TRUE),
        Label("b", Truth.FALSE, Mistake.WRONG_ROW),
        Label("c", Truth.TRUE),
        Label("d", Truth.UNCLEAR),
        Label("not in the claims", Truth.TRUE),
    ]
    by_group = groups(claims, labels)
    assert by_group == {
        "true": {"a", "c"},
        "true_beside_a_false_one": {"a"},
        "false": {"b"},
        "wrong_row": {"b"},
    }
    findings = {"a": Finding.PROVEN, "b": Finding.WRONG, "c": Finding.WRONG}
    scores = score(findings, by_group)
    assert scores["true"]["proven"]["count"] == scores["true"]["wrong"]["count"] == 1
    assert scores["false"]["wrong"]["rate"] == 1
    assert scores["false"]["wrong"]["low"] < 0.5  # one claim proves little


def test_flag_precision() -> None:
    def rates(rate: float) -> dict:
        return {"wrong": {"rate": rate, "low": rate, "high": rate}}

    result = flag_precision({"true": rates(0.1), "false": rates(0.9)})
    assert result["10%"]["value"] == pytest.approx(0.5)
    assert result["50%"]["value"] == pytest.approx(0.9)
    assert flag_precision({"true": rates(0), "false": rates(0)})["5%"]["value"] is None


def test_scoring_todays_method_reports_what_it_cannot_score() -> None:
    examples = load_examples(FIXTURE)
    claims, labels, _ = build(examples, load_gold(FIXTURE))
    first = examples[0]
    prediction = {
        "id": first.id,
        "direct": {"kind": "number", "value": 20},
        "program": "subtract(120, 100)",
    }
    results = score_today(claims, labels, examples, [prediction], {})
    assert results["questions"] == 1
    assert results["claims"] + results["claims_without_a_reply"] == len(claims)
    assert results["rules"]["strict"]["scores"]["true"]["proven"]["count"] == 1


@pytest.mark.dataset
@needs_dev
def test_the_saved_scores_can_be_recomputed(tmp_path: Path, monkeypatch, capsys) -> None:
    def no_api(*args: object, **kwargs: object) -> None:
        raise AssertionError("scoring must not call the API")

    monkeypatch.setattr("veriquant.llm.LLM.ask", no_api)
    for path in RESULTS.glob("*.json*"):
        if path.name != "results.json":
            shutil.copy(path, tmp_path)
    replies = RESULTS / "dev200"
    assert main(["claims", "score", "--out", str(tmp_path), "--replies", str(replies)]) == 0
    assert (tmp_path / "results.json").read_bytes() == (RESULTS / "results.json").read_bytes()

    results = json.loads((RESULTS / "results.json").read_text(encoding="utf-8"))
    report = (RESULTS / "baseline.md").read_text(encoding="utf-8")
    for rule in results["rules"].values():
        assert scores_table(rule["scores"]) in report
        assert precision_table(rule) in report
        assert causes_table(rule) in report
        assert "not_read" not in rule["false_alarm_causes"]
