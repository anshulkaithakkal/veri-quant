"""Command-line entry point."""

import argparse

from veriquant import data


def _data(args: argparse.Namespace) -> int:
    path = data.download()
    print(f"{path}: {len(data.load_examples(path))} questions, checksum ok")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="veriquant")
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("data", help="download and verify the FinQA test set")
    command.set_defaults(run=_data)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.run(args)
