"""Command-line entry point."""

import argparse
import csv
import sys
from dataclasses import replace
from pathlib import Path

import anthropic

from veriquant import data
from veriquant.generate import generate
from veriquant.llm import EFFORT, LLM, MODEL
from veriquant.verify import verify


def _data(args: argparse.Namespace) -> int:
    path = data.download()
    print(f"{path}: {len(data.load_examples(path))} questions, checksum ok")
    return 0


def _example_from_page(page: str, question: str) -> data.Example:
    for example in data.load_examples():
        if example.page == page:
            return replace(example, question=question)
    raise ValueError(f"no page {page!r} in the FinQA test set")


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

    program = generate(LLM(args.model, args.effort), example)
    verdict = verify(program, example)
    print(f"program: {program}")
    if verdict.accepted:
        print(f"answer:  {verdict.value}")
        return 0
    print(f"no answer: {verdict.reason} {verdict.detail}".rstrip())
    return 3


def _add_model_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--model", default=MODEL, help="default: %(default)s")
    command.add_argument("--effort", default=EFFORT, help="default: %(default)s")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="veriquant")
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("data", help="download and verify the FinQA test set")
    command.set_defaults(run=_data)

    command = commands.add_parser("ask", help="answer a question about one report")
    command.add_argument("question")
    command.add_argument("--page", help="a FinQA page, e.g. ETR/2016/page_23.pdf")
    command.add_argument("--table", type=Path, help="CSV file, row names in the first column")
    command.add_argument("--text", type=Path, help="text file with the rest of the report")
    _add_model_options(command)
    command.set_defaults(run=_ask)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except (ValueError, OSError, anthropic.AnthropicError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
