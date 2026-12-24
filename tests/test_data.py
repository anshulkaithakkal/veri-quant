import hashlib
import json
from dataclasses import FrozenInstanceError, asdict, fields
from pathlib import Path

import pytest

from veriquant.data import (
    SPLITS,
    TEST,
    Example,
    Gold,
    Split,
    download,
    load_examples,
    load_gold,
    load_pages,
    sample,
    sample_examples,
)

FIXTURE = Path(__file__).parent / "fixtures" / "mini_finqa.json"
REAL_DATA = Path(__file__).parent.parent / TEST.path

# sample(5, seed=0) on the pinned test.json, recorded once. Do not regenerate this to
# make a failing test pass: a change means every earlier evaluation used other questions.
GOLDEN_IDS = [
    "MMM/2013/page_75.pdf-1",
    "IP/2009/page_45.pdf-4",
    "IP/2006/page_38.pdf-4",
    "NKE/2009/page_43.pdf-1",
    "UA/2011/page_69.pdf-1",
]


def fixture_records() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def write_json(path: Path, obj: object) -> Path:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def ids(examples: list[Example]) -> list[str]:
    return [e.id for e in examples]


# --- leakage -----------------------------------------------------------------


def test_example_fields_are_exactly_the_allowlist() -> None:
    assert {f.name for f in fields(Example)} == {
        "id",
        "pre_text",
        "post_text",
        "table",
        "question",
    }


@pytest.mark.parametrize("name", ["program", "exe_ans", "gold_inds", "model_input"])
def test_model_input_type_has_no_gold_attributes(name: str) -> None:
    # Check the class and a loaded instance: a dataclass field without a default
    # exists only on instances, so a class-only check would miss it.
    assert not hasattr(Example, name)
    for example in load_examples(FIXTURE):
        assert not hasattr(example, name)


def test_no_forbidden_value_reaches_an_example() -> None:
    assert "LEAK_SENTINEL" in FIXTURE.read_text(encoding="utf-8")
    for example in load_examples(FIXTURE):
        assert "LEAK_SENTINEL" not in repr(asdict(example))


# --- loading -----------------------------------------------------------------


def test_load_examples_values_and_shape() -> None:
    first = load_examples(FIXTURE)[0]
    assert first == Example(
        id="AAA/2019/page_1.pdf-1",
        pre_text=("revenue grew during the year .",),
        post_text=("see note 1 .",),
        table=(("", "2019", "2018"), ("revenue", "$ 120", "$ 100")),
        question="what was the change in revenue from 2018 to 2019?",
    )
    hash(first)  # fails if any field holds a mutable list


def test_types_are_frozen() -> None:
    with pytest.raises(FrozenInstanceError):
        load_examples(FIXTURE)[0].question = "changed"  # type: ignore[misc]
    gold = next(iter(load_gold(FIXTURE).values()))
    with pytest.raises(FrozenInstanceError):
        gold.program = "changed"  # type: ignore[misc]


def test_load_gold() -> None:
    gold = load_gold(FIXTURE)
    assert set(gold) == set(ids(load_examples(FIXTURE)))
    assert gold["AAA/2019/page_1.pdf-1"] == Gold(
        id="AAA/2019/page_1.pdf-1", program="subtract(120, 100)", exe_ans=20.0
    )
    assert gold["CCC/2017/page_3.pdf-1"].exe_ans == "yes"


def test_integer_exe_ans_becomes_float(tmp_path: Path) -> None:
    records = fixture_records()
    records[0]["qa"]["exe_ans"] = 20
    gold = load_gold(write_json(tmp_path / "d.json", records))
    assert type(gold[records[0]["id"]].exe_ans) is float


@pytest.mark.parametrize("loader", [load_examples, load_gold])
def test_duplicate_id_raises(tmp_path: Path, loader) -> None:
    records = fixture_records()
    records[1]["id"] = records[0]["id"]
    with pytest.raises(ValueError, match="duplicate id"):
        loader(write_json(tmp_path / "d.json", records))


@pytest.mark.parametrize("key", ["id", "pre_text", "post_text", "table", "qa"])
def test_missing_top_level_key_raises(tmp_path: Path, key: str) -> None:
    records = fixture_records()
    del records[2][key]
    with pytest.raises(ValueError, match=key):
        load_examples(write_json(tmp_path / "d.json", records))


@pytest.mark.parametrize(
    ("loader", "key"),
    [(load_examples, "question"), (load_gold, "program"), (load_gold, "exe_ans")],
)
def test_missing_qa_key_raises(tmp_path: Path, loader, key: str) -> None:
    records = fixture_records()
    del records[2]["qa"][key]
    with pytest.raises(ValueError, match=key):
        loader(write_json(tmp_path / "d.json", records))


def test_wrong_type_raises(tmp_path: Path) -> None:
    records = fixture_records()
    records[0]["pre_text"] = "one string, not a list"
    with pytest.raises(ValueError, match="pre_text"):
        load_examples(write_json(tmp_path / "d.json", records))


def test_pages_carry_company_and_year() -> None:
    page = load_pages(FIXTURE)["BBB/2018/page_7.pdf"]
    assert (page.company, page.year) == ("BBB", 2018)
    example = load_examples(FIXTURE)[1]
    asked = page.ask(example.question)
    assert (asked.page, asked.table, asked.pre_text) == (page.id, example.table, example.pre_text)


# --- sampling ----------------------------------------------------------------


def test_sample_is_deterministic_and_seeded() -> None:
    examples = load_examples(FIXTURE)
    assert ids(sample_examples(examples, 5, 0)) == ids(sample_examples(examples, 5, 0))
    assert ids(sample_examples(examples, 5, 0)) != ids(sample_examples(examples, 5, 1))


def test_sample_is_prefix_stable() -> None:
    examples = load_examples(FIXTURE)
    assert sample_examples(examples, 4, 0)[:2] == sample_examples(examples, 2, 0)


def test_sample_ignores_input_order() -> None:
    examples = load_examples(FIXTURE)
    assert sample_examples(examples[::-1], 3, 0) == sample_examples(examples, 3, 0)


def test_sample_follows_the_hash_order() -> None:
    examples = load_examples(FIXTURE)
    expected = sorted(ids(examples), key=lambda i: hashlib.sha256(f"7:{i}".encode()).hexdigest())
    assert ids(sample_examples(examples, 5, 7)) == expected


@pytest.mark.parametrize("n", [0, -1, 6])
def test_sample_rejects_bad_n(n: int) -> None:
    with pytest.raises(ValueError):
        sample_examples(load_examples(FIXTURE), n, 0)


def test_sample_loads_from_path() -> None:
    assert sample(3, seed=0, path=FIXTURE) == sample_examples(load_examples(FIXTURE), 3, 0)


# --- download (file:// URLs, no network) -------------------------------------

FIXTURE_SHA256 = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()


def fetch(dest: Path, url: str = FIXTURE.as_uri(), **overrides) -> Path:
    split = Split(**({"name": "mini", "sha256": FIXTURE_SHA256, "count": 5} | overrides))
    return download(split, dest, url)


def test_download_writes_verified_file(tmp_path: Path) -> None:
    dest = fetch(tmp_path / "sub" / "test.json")
    assert dest.read_bytes() == FIXTURE.read_bytes()
    assert list(dest.parent.iterdir()) == [dest]


@pytest.mark.parametrize("bad", [{"sha256": "0" * 64}, {"count": 6}], ids=["hash", "count"])
def test_failed_download_leaves_nothing(tmp_path: Path, bad: dict) -> None:
    with pytest.raises(ValueError):
        fetch(tmp_path / "test.json", **bad)
    assert list(tmp_path.iterdir()) == []


def test_second_download_is_a_no_op(tmp_path: Path) -> None:
    dest = fetch(tmp_path / "test.json")
    # An unreachable URL proves nothing is fetched again.
    assert fetch(dest, url=(tmp_path / "missing.json").as_uri()) == dest


def test_existing_file_with_wrong_hash_raises_and_is_kept(tmp_path: Path) -> None:
    dest = tmp_path / "test.json"
    dest.write_text("tampered")
    with pytest.raises(ValueError) as error:
        fetch(dest)
    assert FIXTURE_SHA256 in str(error.value)
    assert hashlib.sha256(b"tampered").hexdigest() in str(error.value)
    assert dest.read_text() == "tampered"


# --- real file ---------------------------------------------------------------


@pytest.mark.dataset
@pytest.mark.parametrize("split", SPLITS.values(), ids=SPLITS)
def test_real_file_parses_completely(split: Split) -> None:
    path = REAL_DATA.with_name(split.path.name)
    if not path.exists():
        pytest.skip("run `veriquant data` first")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == split.sha256
    examples = load_examples(path)
    assert len(examples) == split.count
    assert set(load_gold(path)) == set(ids(examples))


@pytest.mark.dataset
@pytest.mark.skipif(not REAL_DATA.exists(), reason="run `veriquant data` first")
def test_golden_sample_ids() -> None:
    assert ids(sample(5, seed=0, path=REAL_DATA)) == GOLDEN_IDS
