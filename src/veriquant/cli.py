"""Command-line entry point."""

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import anthropic

from veriquant import baseline, claims, data, evaluate
from veriquant.generate import generate
from veriquant.llm import EFFORT, LLM, MODEL
from veriquant.verify import cross_check, verify


def _data(args: argparse.Namespace) -> int:
    for split in data.SPLITS.values():
        path = data.download(split)
        print(f"{path}: {split.count} questions, checksum ok")
    return 0


def _dataset(split: data.Split = data.TEST) -> Path:
    """The path of a split, downloading it the first time."""
    if not split.path.exists():
        print(f"downloading FinQA to {split.path}", file=sys.stderr)
        data.download(split)
    return split.path


def _example_from_page(page_id: str, question: str) -> data.Example:
    page = data.load_pages(_dataset()).get(page_id)
    if page is None:
        raise ValueError(f"no page {page_id!r} in the FinQA test set")
    return page.ask(question)


def _example_from_files(table: Path | None, text: Path | None, question: str) -> data.Example:
    rows: list[list[str]] = []
    if table:
        with table.open(encoding="utf-8-sig", newline="") as file:
            rows = [row for row in csv.reader(file) if row]
    lines = text.read_text(encoding="utf-8").splitlines() if text else []
    return data.Example(
        id="local",
        pre_text=tuple(line for line in lines if line.strip()),
        post_text=(),
        table=tuple(tuple(row) for row in rows),
        question=question,
    )


def _ask(args: argparse.Namespace) -> int:
    if args.page:
        if args.table or args.text:
            raise ValueError("use either --page or --table/--text")
        example = _example_from_page(args.page, args.question)
    elif args.table or args.text:
        example = _example_from_files(args.table, args.text, args.question)
    else:
        raise ValueError("give the report with --page, or with --table and/or --text")

    llm = LLM(args.model, args.effort)
    program = generate(llm, example)
    verdict = verify(program, example)
    if args.cross_check and verdict.accepted:
        direct = baseline.to_value(baseline.answer(llm, example))
        verdict = cross_check(verdict, direct, example.question)
    print(f"program: {program}")
    if verdict.accepted:
        print(f"answer:  {verdict.value}")
        return 0
    print(f"no answer: {verdict.reason} {verdict.detail}".rstrip())
    return 3


def _eval(args: argparse.Namespace) -> int:
    split = data.SPLITS[args.split]
    examples = data.load_examples(_dataset(split))
    if args.limit:
        examples = data.sample_examples(examples, args.limit, args.seed)
    llm = LLM(args.model, args.effort)
    predictions = evaluate.predict(llm, examples, args.workers)
    run = {
        "split": split.name,
        "model": llm.model,
        "effort": llm.effort,
        "input_tokens": llm.input_tokens,
        "output_tokens": llm.output_tokens,
        "cost_usd": llm.cost,
    }
    evaluate.write_predictions(args.out / "predictions.jsonl", predictions)
    text = json.dumps(run, indent=2) + "\n"
    (args.out / "run.json").write_text(text, encoding="utf-8", newline="\n")
    return _score(args)


def _score(args: argparse.Namespace) -> int:
    run = json.loads((args.out / "run.json").read_text(encoding="utf-8"))
    path = _dataset(data.SPLITS[run["split"]])
    results = evaluate.score(
        evaluate.read_predictions(args.out / "predictions.jsonl"),
        data.load_examples(path),
        data.load_gold(path),
    )
    text = json.dumps({"run": run, **results}, indent=2) + "\n"
    (args.out / "results.json").write_text(text, encoding="utf-8", newline="\n")
    print(evaluate.markdown(results))
    print(f"\nabstentions: {results['abstentions']}")
    if run["cost_usd"] is not None:
        print(f"cost: ${run['cost_usd']:.4f} for {results['questions']} questions")
    return 0


def _claims_build(args: argparse.Namespace) -> int:
    split = data.SPLITS[args.split]
    path = _dataset(split)
    examples = data.sample_examples(data.load_examples(path), args.limit, args.seed)
    built, labels, counts = claims.build(examples, data.load_gold(path))
    claims.write_jsonl(args.out / "claims.jsonl", built)
    claims.write_jsonl(args.out / "labels.jsonl", labels)
    text = json.dumps({"split": split.name, "seed": args.seed, **counts}, indent=2) + "\n"
    (args.out / "counts.json").write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    return 0


def _claims_examples(folder: Path) -> list[data.Example]:
    """The reports behind a saved set of claims."""
    split = json.loads((folder / "counts.json").read_text(encoding="utf-8"))["split"]
    return data.load_examples(_dataset(data.SPLITS[split]))


def _claims_sheet(args: argparse.Namespace) -> int:
    picked = claims.pick_for_hand_check(
        claims.read_claims(args.out / "claims.jsonl"),
        claims.read_labels(args.out / "labels.jsonl"),
    )
    text, items = claims.sheet(picked, _claims_examples(args.out))
    args.to.mkdir(parents=True, exist_ok=True)
    (args.to / "sheet.md").write_text(text, encoding="utf-8", newline="\n")
    data_text = json.dumps(items, indent=1) + "\n"
    (args.to / "sheet.json").write_text(data_text, encoding="utf-8", newline="\n")
    print(f"{len(items)} claims to check in {args.to / 'sheet.md'}")
    return 0


def _claims_score(args: argparse.Namespace) -> int:
    results = claims.score_today(
        claims.read_claims(args.out / "claims.jsonl"),
        claims.read_labels(args.out / "labels.jsonl"),
        _claims_examples(args.out),
        evaluate.read_predictions(args.replies / "predictions.jsonl"),
        claims.read_causes(args.out / "false-alarms.jsonl"),
    )
    text = json.dumps(results, indent=2) + "\n"
    (args.out / "results.json").write_text(text, encoding="utf-8", newline="\n")
    print(
        f"{results['claims']} claims from {results['questions']} questions; "
        f"{results['claims_without_a_reply']} claims have no saved reply"
    )
    for name, rule in results["rules"].items():
        print(f"\n{name} rule\n\n{claims.scores_table(rule['scores'])}")
        print(f"\n{claims.causes_table(rule)}")
        print(f'\nHow often a "wrong" flag would be right\n\n{claims.precision_table(rule)}')
    return 0


def _load(args: argparse.Namespace) -> int:
    from veriquant.store import Store

    url = os.environ.get("DATABASE_URL")
    if not url:
        raise ValueError("set DATABASE_URL, e.g. postgresql://user:password@localhost/veriquant")
    pages = data.load_pages(_dataset()).values()
    with Store(url) as store:
        store.create_tables()
        store.add_pages(pages)
    print(f"loaded {len(pages)} report pages")
    return 0


def _index(args: argparse.Namespace) -> int:
    from veriquant.retrieve import INDEX_DIR, Retriever, load_embedder

    pages = data.load_pages(_dataset()).values()
    Retriever.build(load_embedder(), pages).save()
    print(f"indexed {len(pages)} report pages in {INDEX_DIR}")
    return 0


def _recall(args: argparse.Namespace) -> int:
    from veriquant.retrieve import EMBEDDING_MODEL, Retriever, load_embedder, recall

    retriever = Retriever.load(load_embedder())
    examples = data.load_examples(_dataset())
    ks = (1, 5, 10)
    results = {
        "embedding_model": EMBEDDING_MODEL,
        "questions": len(examples),
        "all_pages": recall(retriever, examples, ks, filtered=False),
        "same_company_and_year": recall(retriever, examples, ks, filtered=True),
    }
    text = json.dumps(results, indent=2) + "\n"
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "retrieval.json").write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    return 0


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    if not os.environ.get("DATABASE_URL"):
        raise ValueError("set DATABASE_URL, e.g. postgresql://user:password@localhost/veriquant")
    uvicorn.run("veriquant.api:from_environment", factory=True, host=args.host, port=args.port)
    return 0


def _add_model_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--model", default=MODEL, help="default: %(default)s")
    command.add_argument("--effort", default=EFFORT, help="default: %(default)s")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="veriquant")
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("data", help="download and verify FinQA")
    command.set_defaults(run=_data)

    command = commands.add_parser("ask", help="answer a question about one report")
    command.add_argument("question")
    command.add_argument("--page", help="a FinQA page, e.g. ETR/2016/page_23.pdf")
    command.add_argument("--table", type=Path, help="CSV file, row names in the first column")
    command.add_argument("--text", type=Path, help="text file with the rest of the report")
    command.add_argument(
        "--cross-check",
        action="store_true",
        help="also ask for the answer directly, and decline if the two differ (second API call)",
    )
    _add_model_options(command)
    command.set_defaults(run=_ask)

    command = commands.add_parser("eval", help="run and score the benchmark (calls the API)")
    command.add_argument("--split", choices=data.SPLITS, default="test")
    command.add_argument("--limit", type=int, help="use a seeded sample instead of every question")
    command.add_argument("--seed", type=int, default=0)
    command.add_argument("--workers", type=int, default=8)
    command.add_argument("--out", type=Path, default=Path("results"))
    _add_model_options(command)
    command.set_defaults(run=_eval)

    command = commands.add_parser("score", help="score saved predictions again (no API calls)")
    command.add_argument("--out", type=Path, default=Path("results"))
    command.set_defaults(run=_score)

    group = commands.add_parser("claims", help="build and score the claims test set")
    claims_commands = group.add_subparsers(dest="claims_command", required=True)

    command = claims_commands.add_parser("build", help="make true and false claims from FinQA")
    command.add_argument("--split", choices=data.SPLITS, default="dev")
    command.add_argument("--limit", type=int, default=300, help="questions to use")
    command.add_argument("--seed", type=int, default=0)
    command.add_argument("--out", type=Path, default=Path("results/claims"))
    command.set_defaults(run=_claims_build)

    command = claims_commands.add_parser("sheet", help="lay out 50 claims to check by hand")
    command.add_argument("--out", type=Path, default=Path("results/claims"), help="the claims")
    command.add_argument("--to", type=Path, required=True, help="folder for the sheet")
    command.set_defaults(run=_claims_sheet)

    command = claims_commands.add_parser(
        "score", help="score version 0.1.1 on the claims from saved replies (no API calls)"
    )
    command.add_argument("--out", type=Path, default=Path("results/claims"), help="the claims")
    command.add_argument(
        "--replies",
        type=Path,
        default=Path("results/claims/dev200"),
        help="folder written by `veriquant eval --out`, default: %(default)s",
    )
    command.set_defaults(run=_claims_score)

    command = commands.add_parser("load", help="load the FinQA report pages into Postgres")
    command.set_defaults(run=_load)

    command = commands.add_parser("index", help="build the FAISS index of report pages")
    command.set_defaults(run=_index)

    command = commands.add_parser("recall", help="measure how often retrieval finds the page")
    command.add_argument("--out", type=Path, default=Path("results"))
    command.set_defaults(run=_recall)

    command = commands.add_parser("serve", help="run the HTTP API")
    command.add_argument("--host", default="127.0.0.1", help="default: %(default)s")
    command.add_argument("--port", type=int, default=8000, help="default: %(default)s")
    command.set_defaults(run=_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except (ValueError, OSError, anthropic.AnthropicError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
