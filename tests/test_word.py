"""Reports in Word: what is read, and where the comments go."""

import io
import json
from pathlib import Path
from typing import Any

import docx
import pytest
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

from test_check import INCOME, entry
from test_report import offline  # noqa: F401
from veriquant import cli
from veriquant.memo import read_memo
from veriquant.word import Comment, read_document, with_comments

NAME = Path("report.docx")


def saved(file: Any) -> bytes:
    data = io.BytesIO()
    file.save(data)
    return data.getvalue()


def report() -> Any:
    file = docx.Document()
    file.add_heading("Results", 1)
    line = file.add_paragraph("Revenue rose to ")
    line.add_run("$431").bold = True  # Word divides a number wherever its look changes
    line.add_run(".0 million, up from $412.6 million.")
    for text in ("Rail: 5%", "Road: 7%"):
        file.add_paragraph(text, style="List Bullet")
    table = file.add_table(rows=3, cols=3)
    cells = (("USD in millions", "2023", "2024"), ("Revenue", "412.6", "431.0"), ("Tax", "", "9.5"))
    for row, texts in enumerate(cells):
        for column, text in enumerate(texts):
            table.cell(row, column).text = text
    file.add_paragraph("We have 212 people.")
    return file


def test_word_reads_like_markdown() -> None:
    document = read_document(saved(report()), NAME)
    assert document.text == (
        "# Results\n\nRevenue rose to $431.0 million, up from $412.6 million.\n\n"
        "- Rail: 5%\n- Road: 7%\n\n"
        "| USD in millions | 2023 | 2024 |\n|---|---|---|\n| Revenue | 412.6 | 431.0 |\n"
        "| Tax |  | 9.5 |\n\nWe have 212 people.\n"
    )
    numbers = {n.text: n for n in read_memo(document.text).checked}
    assert numbers["431.0"].labels[:2] == ("Revenue", "2024")
    assert numbers["9.5"].labels[:2] == ("Tax", "2024")
    assert document.places[numbers["9.5"].line] == "Table 1, row 3"
    assert document.places[numbers["212"].line] == "Paragraph 5"
    assert not document.unread


def test_a_merged_cell_keeps_the_columns_in_place() -> None:
    file = docx.Document()
    table = file.add_table(rows=2, cols=3)
    for column, text in enumerate(("Name", "2023", "2024")):
        table.cell(0, column).text = text
    table.cell(1, 0).merge(table.cell(1, 1)).text = "Revenue"
    table.cell(1, 2).text = "431.0"
    (number,) = (n for n in read_memo(read_document(saved(file), NAME).text).checked)
    assert number.labels[:2] == ("Revenue", "2024")


def commented(data: bytes) -> dict[str, str]:
    """The words that each comment is about."""
    file = docx.Document(io.BytesIO(data))
    found = {}
    for comment in file.comments:
        inside, words = False, []
        for element in file.element.body.iter():
            name = element.tag.rpartition("}")[2]
            if name.startswith("commentRange"):
                same = element.get(qn("w:id")) == str(comment.comment_id)
                inside = name == "commentRangeStart" if same else inside
            elif name == "t" and inside:
                words.append(element.text)
        found[comment.text] = "".join(words)
    return found


def test_a_comment_covers_exactly_its_number() -> None:
    data = saved(report())
    document = read_document(data, NAME)
    comments = [
        Comment(number.start, number.end, f"about {number.text} on {number.line}")
        for number in read_memo(document.text).checked
    ]
    copy = with_comments(data, NAME, "summary", comments)
    found = commented(copy)
    assert found.pop("summary") == "Results"
    assert len(found) == len(comments) == 8
    assert all(said.startswith(f"about {words.strip()} on") for said, words in found.items())
    assert read_document(copy, NAME).text == document.text
    # The look of the words stays: "$431" is still the only bold part.
    runs = docx.Document(io.BytesIO(copy)).paragraphs[1].runs
    assert "".join(run.text for run in runs if run.bold) == "$431"


def test_tracked_changes_are_refused() -> None:
    file = report()
    added = '<w:ins {} w:id="1" w:author="A"><w:r><w:t>5</w:t></w:r></w:ins>'
    file.paragraphs[1]._p.append(parse_xml(added.format(nsdecls("w"))))
    with pytest.raises(ValueError, match="accept or reject"):
        read_document(saved(file), NAME)


def test_what_is_not_read_is_named() -> None:
    file = report()
    file.sections[0].footer.paragraphs[0].text = "7"  # a page number
    assert not read_document(saved(file), NAME).unread
    file.sections[0].header.paragraphs[0].text = "Revenue of $500 million"
    box = (
        "<w:r {}><w:pict><v:shape xmlns:v='urn:schemas-microsoft-com:vml'><v:textbox>"
        "<w:txbxContent><w:p><w:r><w:t>Costs of $90 million</w:t></w:r></w:p></w:txbxContent>"
        "</v:textbox></v:shape></w:pict></w:r>"
    )
    file.paragraphs[1]._p.append(parse_xml(box.format(nsdecls("w"))))
    document = read_document(saved(file), NAME)
    assert set(document.unread) == {"a page header", "a text box"}
    assert "$90 million" not in document.text


def test_a_report_with_unread_figures_is_never_all_proven(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "income.csv").write_text(INCOME, encoding="utf-8")
    math = "http://schemas.openxmlformats.org/officeDocument/2006/math"
    formula = f'<m:oMath xmlns:m="{math}"><m:r><m:t>431.0 + 5</m:t></m:r></m:oMath>'
    for name, code in (("plain", 0), ("formula", 3)):
        file = docx.Document()
        line = file.add_paragraph("Revenue was $431.0 million in 2024.")
        if name == "formula":
            line._p.append(parse_xml(formula))
        file.save(str(tmp_path / f"{name}.docx"))
        base = ["check", f"{name}.docx", "--source", "income.csv", "--prepare", name]
        assert cli.main(base) == 0
        text = read_document((tmp_path / f"{name}.docx").read_bytes(), NAME).text
        (number,) = read_memo(text).checked
        reply = json.dumps({"figures": [entry(number.id, number.text, "A1.3")]})
        (tmp_path / name / "reply-1.json").write_text(reply, "utf-8")
        capsys.readouterr()
        assert cli.main(["check", "--finish", name]) == code
        assert ("a formula of the report" in capsys.readouterr().err) == (name == "formula")


@pytest.mark.parametrize("data", [b"", b"PK\x03\x04 no", b"plain text"])
def test_no_word_file(data: bytes) -> None:
    with pytest.raises(ValueError, match="cannot be read as a Word file"):
        read_document(data, NAME)


def test_a_check_of_a_word_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    file = docx.Document()
    file.add_paragraph("Revenue was $431.0 million in 2024.")
    file.add_paragraph("Revenue was $421.6 million in 2023.")
    data = saved(file)
    (tmp_path / "report.docx").write_bytes(data)
    (tmp_path / "income.csv").write_text(INCOME, encoding="utf-8")
    base = ["check", "report.docx", "--source", "income.csv", "--prepare", "job"]
    assert cli.main(base) == 0
    numbers = read_memo(read_document(data, NAME).text).checked
    wrong = {"verdict": "contradicted", "description": "same"}
    figures = [
        entry(numbers[0].id, numbers[0].text, "A1.3"),
        entry(numbers[1].id, numbers[1].text, "A1.2", **wrong),
    ]
    (tmp_path / "job" / "reply-1.json").write_text(json.dumps({"figures": figures}), "utf-8")
    capsys.readouterr()
    assert cli.main(["check", "--finish", "job"]) == 4
    captured = capsys.readouterr()
    assert "1 of 2 numbers needs your eyes: 1 wrong. 1 proven." in captured.out
    assert '1. Paragraph 2: "Revenue was $421.6 million in 2023"' in captured.out
    assert "report-checked.docx" in captured.err
    found = commented((tmp_path / "job" / "report-checked.docx").read_bytes())
    (wrong_one,) = (text for text, words in found.items() if words.strip() == "$421.6 million")
    assert wrong_one.startswith("WRONG\n") and "Source gives:" in wrong_one
    assert len(found) == 2  # and the summary
    assert (tmp_path / "report.docx").read_bytes() == data
