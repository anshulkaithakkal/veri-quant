from decimal import Decimal
from pathlib import Path

import pytest

from veriquant.library import Library, holds_figure, quote_in, sources_from

TABLE = "USD in millions,2023,2024\nRevenue,412.6,431.0\nEurope,,\nRevenue,10.5,n/a\n"
NOTES = """\
# Liquidity

Average deposits were $5.2 billion for the three
months ended June 30, 2024, up 4% from a year earlier.

Headcount was 1,250 at year end. The fee was $431,000.

(dollars in thousands)
Service fees      1,204     (94)
Other income        310      275

| in millions | 2024 | 2023 |
| --- | --- | --- |
| Net loss | (94) | 12.5 |

balance at december 31 | 2024 | 2023
cash | $ 5.1 | $ 4.8
"""


def write(folder: Path, name: str, text: str) -> str:
    (folder / name).write_text(text, encoding="utf-8")
    return str(folder / name)


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return sources_from([write(tmp_path, "income.csv", TABLE), write(tmp_path, "notes.md", NOTES)])


def test_a_table_cell(library: Library) -> None:
    place = library.find("A1.2")
    assert place and place.cell.value == Decimal("431.0")
    assert (place.source, place.full_name, place.heading) == ("income", "Revenue", "2024")
    assert place.description == "USD in millions | Revenue | 2024"
    europe = library.find("A2.1")
    assert europe and europe.full_name == "Europe > Revenue"


def test_a_figure_in_a_sentence(library: Library) -> None:
    place = library.find("B3.1")
    assert place and (place.cell.raw, place.unit.scale) == ("$5.2 billion", 10**9)
    assert place.section == "Liquidity"
    # The whole sentence, although it runs over two lines.
    assert place.quote == (
        "Average deposits were $5.2 billion for the three months ended June 30, 2024,"
        " up 4% from a year earlier."
    )
    rise = library.find("B4.1")
    assert rise and (rise.cell.raw, rise.direction) == ("4%", "up")


def test_plain_figures_in_sentences_mean_what_they_say(library: Library) -> None:
    headcount, fee = library.find("B6.1"), library.find("B6.2")
    assert headcount and (headcount.cell.value, headcount.unit.scale) == (1250, 1)
    assert fee and (fee.cell.value, fee.unit.scale) == (431000, 1)


def test_columns_made_with_spaces(library: Library) -> None:
    place = library.find("B9.2")
    assert place and (place.name, place.cell.value, place.unit.scale) == ("Service fees", -94, 1000)
    assert place.title == "(dollars in thousands)"
    assert place.quote == "Service fees 1,204 (94)"


def test_tables_in_text(library: Library) -> None:
    loss = library.find("B14.1")
    assert loss and (loss.name, loss.heading, loss.cell.value) == ("Net loss", "2024", -94)
    assert loss.unit.scale == 10**6
    cash = library.find("B17.2")  # a table without the line of dashes
    assert cash and (cash.name, cash.heading, cash.cell.value) == ("cash", "2023", Decimal("4.8"))


def test_units_fill_in_only_what_is_not_stated(tmp_path: Path) -> None:
    text = "a | 2024\ncash | 5.1\n\nCash was $6 or $7 million.\n"
    source = sources_from([write(tmp_path, "a.txt", text)], "billions")
    assert [place.unit.scale for place in source.places()] == [10**9, 1, 10**6]
    without = sources_from([write(tmp_path, "a.txt", text)])
    assert [place.unit.scale for place in without.places()] == [None, 1, 10**6]


@pytest.mark.parametrize(
    "address",
    ["", "A", "A1", "A1.3x", "A0.1", "A1.0", "A9.1", "A1.9", "C1.1", "a1.1", "B1.1", "A1.1.1"],
)
def test_addresses_that_do_not_exist(library: Library, address: str) -> None:
    assert library.find(address) is None


def test_render_shows_an_address_for_every_figure(library: Library) -> None:
    text = library.render()
    assert "=== Source A: income (table) ===\nTitle: USD in millions" in text
    assert "Columns: .1 = 2023 | .2 = 2024\nA1 Revenue | .1 412.6 | .2 431.0" in text
    assert "A2 Europe > Revenue | .1 10.5\n" in text
    assert "B3 Average deposits were $5.2 billion for the three {.1 = $5.2 billion}" in text
    assert "B14 | Net loss | (94) | 12.5 | {.1 = (94); .2 = 12.5}" in text


def test_quotes_must_be_in_the_file(library: Library) -> None:
    table, notes = library.sources
    assert quote_in("deposits were  $5.2 billion for the three months ended", notes, 3)
    assert not quote_in("deposits were  $5.2 billion for the three months ended", notes, 17)
    assert not quote_in("deposits were $5.3 billion", notes, 3)
    assert not quote_in("", notes, 3)
    assert not quote_in("Revenue", table, 1)


@pytest.mark.parametrize(
    ("quote", "figure", "held"),
    [
        ("an increase of 8% from", "8%", True),
        ("an increase of 18% from", "8%", False),
        ("sales of 5.25", "5.2", False),
        ("sales of 5.2.", "5.2", True),
        ("a loss of (94)", "(94)", True),
        ("we paid 1,200", "200", False),
    ],
)
def test_a_quote_must_hold_the_whole_figure(quote: str, figure: str, held: bool) -> None:
    assert holds_figure(quote, figure) is held


def test_an_address_may_be_a_whole_line(library: Library) -> None:
    assert library.row_of("B3") == library.row_of("B3.1") == (library.sources[1], 3)
    assert library.row_of("Z3") is None
    assert library.row_of("nothing") is None


def names(*specs: str) -> list[str]:
    return [source.name for source in sources_from(specs).sources]


def test_given_names(tmp_path: Path) -> None:
    file = write(tmp_path, "income.csv", TABLE)
    assert names(f"q2={file}", file) == ["q2", "income"]
    with pytest.raises(ValueError, match="two sources are called q2"):
        names(f"q2={file}", f"q2={file}")
    with pytest.raises(ValueError, match="name before = is empty"):
        names(f"={file}")
    with pytest.raises(ValueError, match="the most is 26"):
        names(*[f"n{i}={file}" for i in range(27)])


def test_files_that_share_a_name(tmp_path: Path) -> None:
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
    table, text = write(tmp_path, "2014.csv", TABLE), write(tmp_path, "2014.txt", NOTES)
    other = write(tmp_path, "2015.csv", TABLE)
    assert names(table, text, other) == ["2014.csv", "2014.txt", "2015"]
    first, second = (write(tmp_path / folder, "2014.csv", TABLE) for folder in ("a", "b"))
    assert names(first, second) == ["a/2014.csv", "b/2014.csv"]
    assert names(first, second, text) == ["a/2014.csv", "b/2014.csv", "2014.txt"]
    # The figures carry the same name as their source.
    assert next(sources_from([table, text]).places()).source == "2014.csv"


def test_a_file_gives_way_to_a_name_the_user_typed(tmp_path: Path) -> None:
    table, other = write(tmp_path, "income.csv", TABLE), write(tmp_path, "x.csv", TABLE)
    assert names(f"income={other}", table) == ["income", "income.csv"]


def test_the_same_file_twice_is_read_once(tmp_path: Path) -> None:
    file = write(tmp_path, "income.csv", TABLE)
    assert names(file, file, str(tmp_path / "." / "income.csv")) == ["income"]


def test_a_file_name_may_contain_an_equals_sign(tmp_path: Path) -> None:
    assert names(write(tmp_path, "a=b.csv", TABLE)) == ["a=b"]


@pytest.mark.parametrize("name", ["a.pdf", "a.xls", "a"])
def test_other_file_types_are_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match=r"must be one of \.csv, \.xlsx, \.xlsm, \.txt, \.md"):
        sources_from([write(tmp_path, name, "x")])


def test_empty_and_missing_text(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="is empty"):
        sources_from([write(tmp_path, "a.txt", " \n")])
    with pytest.raises(OSError):
        sources_from([str(tmp_path / "missing.txt")])
