from pathlib import Path

import pytest

from fakes import FakeClient
from veriquant import cli, data
from veriquant.data import Example
from veriquant.generate import generate, render
from veriquant.llm import LLM

EXAMPLE = Example("A-1", ("before",), ("after",), (("", "2019"), ("sales", "$ 120")), "sales?")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    client = FakeClient()
    monkeypatch.setattr(cli, "LLM", lambda model, effort: LLM(model, effort, None, client))
    return client


def test_render_contains_the_whole_report() -> None:
    assert render(EXAMPLE) == (
        "<report>\nbefore\n\n | 2019\nsales | $ 120\n\nafter\n</report>\n\nQuestion: sales?"
    )


@pytest.mark.parametrize(
    ("text", "program"),
    [('{"program": "add(1, 2)"}', "add(1, 2)"), ('{"program": null}', None)],
)
def test_generate(text: str, program: str | None) -> None:
    assert generate(LLM(cache_dir=None, client=FakeClient(text)), EXAMPLE) == program


def test_generate_without_a_usable_reply() -> None:
    client = FakeClient("", stop_reason="refusal")
    assert generate(LLM(cache_dir=None, client=client), EXAMPLE) is None


def test_ask_about_local_files(client: FakeClient, tmp_path: Path, capsys) -> None:
    client.texts = ['{"program": "subtract(1200, 1000), divide(#0, 1000)"}']
    table = tmp_path / "table.csv"
    table.write_text(',2019,2018\nsales,"$ 1,200","$ 1,000"\n', encoding="utf-8")
    assert cli.main(["ask", "sales growth?", "--table", str(table)]) == 0
    assert "answer:  0.2" in capsys.readouterr().out
    assert "sales | $ 1,200 | $ 1,000" in client.requests[0]["messages"][0]["content"]


def test_ask_declines_when_a_number_is_made_up(client: FakeClient, tmp_path: Path, capsys) -> None:
    client.texts = ['{"program": "subtract(1300, 1000)"}']
    text = tmp_path / "report.txt"
    text.write_text("sales fell to 1,000 .", encoding="utf-8")
    assert cli.main(["ask", "change in sales?", "--text", str(text)]) == 3
    assert "no answer: number_not_found 1300" in capsys.readouterr().out


@pytest.mark.parametrize(("direct", "code"), [(20, 0), (25, 3)])
def test_ask_with_cross_check(client: FakeClient, tmp_path: Path, direct: int, code: int) -> None:
    client.texts = [
        '{"program": "subtract(120, 100)"}',
        f'{{"kind": "number", "value": {direct}}}',
    ]
    text = tmp_path / "report.txt"
    text.write_text("sales rose from 100 to 120 .", encoding="utf-8")
    assert cli.main(["ask", "change in sales?", "--text", str(text), "--cross-check"]) == code


def test_ask_about_a_page_downloads_the_data_once(
    client: FakeClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = Path(__file__).parent / "fixtures" / "mini_finqa.json"
    page = next(iter(data.load_pages(fixture)))
    downloads = []

    def download(split: data.Split) -> None:
        downloads.append(split.name)
        split.path.write_bytes(fixture.read_bytes())

    monkeypatch.setattr(data, "DATA_DIR", tmp_path)
    monkeypatch.setattr(data, "download", download)
    client.texts = ['{"program": "add(const_1, const_1)"}'] * 2
    for _ in range(2):
        assert cli.main(["ask", "anything?", "--page", page]) == 0
    assert downloads == ["test"]


def test_ask_needs_a_report(capsys) -> None:
    assert cli.main(["ask", "anything?"]) == 1
    assert "error: give the report" in capsys.readouterr().err
