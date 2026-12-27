"""Command-line entry point."""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from typing import Any

import anthropic

from veriquant import baseline, check, claims, data, evaluate, handoff, report
from veriquant.again import still_valid
from veriquant.generate import generate
from veriquant.library import Library, read_sources, sources_from
from veriquant.llm import CACHE_DIR, EFFORT, LLM, MODEL
from veriquant.memo import read_memo
from veriquant.source import decode
from veriquant.units import SCALES
from veriquant.verify import cross_check, verify
from veriquant.word import read_document, refuse_other_types, with_comments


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


SAMPLE = Path(__file__).parent / "sample"
BY_HAND = "sample, with a reply written by hand and not by a model"
MAX_COST = 0.50  # USD


def _check(args: argparse.Namespace) -> int:
    memo_path, sources, replies = args.memo, args.source, args.reply
    if args.again:
        if args.units or args.example:
            args.usage_error("--again takes a changed memo or --source, and nothing else")
        return _again(args.again, memo_path, sources)
    if args.finish:
        if memo_path or sources or args.units or args.example:
            args.usage_error("--finish knows the files already, so give no others")
        return _finish(args)
    if args.example:
        if memo_path or sources or replies or args.save_request or args.prepare:
            args.usage_error("--example uses its own files, so give no others")
        memo_path, sources = SAMPLE / "memo.md", [str(SAMPLE / "income.csv")]
        replies = [SAMPLE / "reply.json"]
        print(f"sample files: {memo_path} and {sources[0]}", file=sys.stderr)
    elif not memo_path or not sources:
        args.usage_error("give a memo and at least one --source, or use --example")
    refuse_other_types(memo_path)
    memo_bytes = memo_path.read_bytes()
    document = read_document(memo_bytes, memo_path)
    memo = document.text
    digest = hashlib.sha256(memo_bytes).hexdigest()
    library = sources_from(sources, args.units)
    check.refuse_memo_as_source(digest, library)
    if args.prepare:
        return _prepare(args.prepare, memo_path, digest, memo, library, args.units)

    offline = replies or args.save_request
    llm = LLM(
        args.model,
        args.effort,
        None if args.no_cache else CACHE_DIR,
        max_cost=None if offline else args.max_cost,
    )
    if args.save_request:
        return _save_request(args.save_request, memo, library, llm)
    if replies:
        answers = check.answers_from([part for path in replies for part in _replies(path)], memo)
        cost, model = "Cost: $0.00 (reply from a file).", "from a file"
        if args.example:
            cost, model = f"Cost: $0.00 ({BY_HAND}).", BY_HAND
    else:
        answers = _ask_model(memo, memo_path, library, llm)
        cost = f"Cost: ${llm.new_cost:.4f}."
        model = llm.model
    done = check.judge(document, library, answers)
    if args.json:
        result = report.as_json(done, str(memo_path), digest, model, llm.new_cost or 0.0)
        return _show(done, json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    return _show(done, report.text(done, memo_path.name, cost, by_model=not args.example))


def _show(done: check.Check, output: str) -> int:
    for notice in done.notices:
        print(f"note: {notice}", file=sys.stderr)
    # Windows would otherwise use an old code page when the output goes to a file.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(output, end="")
    return report.exit_code(done)


def _prepare(
    folder: Path, memo_path: Path, digest: str, memo: str, library: Library, units: str | None
) -> int:
    count = handoff.prepare(folder, memo_path, digest, memo, library, units)
    replies = "reply-1.json" if count == 1 else f"reply-1.json to reply-{count}.json"
    print(
        f"Wrote {folder / handoff.QUESTIONS}. Nothing was sent.\n"
        f"Next, have an AI follow that file. It should write {replies} into the same folder.\n"
        f'Then run: veriquant check --finish "{folder}"'
    )
    return 0


def _again(folder: Path, memo_path: Path | None, sources: list[str]) -> int:
    """Prepare a check of the edited files that asks only about what the edit may have changed."""
    old = handoff.load(folder, before=True)
    answers = _answers(old, folder)
    now_path, files, units = handoff.files_of(folder)
    memo_path = memo_path or now_path
    refuse_other_types(memo_path)
    data = memo_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    memo = read_document(data, memo_path).text
    library = sources_from(sources, units) if sources else read_sources(files, units)
    check.refuse_memo_as_source(digest, library)
    was = [old.memo_sha256, *(source.sha256 for source in old.library.sources)]
    if was == [digest, *(source.sha256 for source in library.sources)]:
        print(f"Nothing has changed since {folder}, so its report still holds.")
        return 0
    kept = still_valid(old.memo.text, old.library, answers, memo, library)
    new = handoff.next_folder(folder)
    count = handoff.prepare(
        new, memo_path, digest, memo, library, units, kept, str(folder.resolve())
    )
    asked = sum(number.value is not None for number in read_memo(memo).checked) - len(kept)
    many = "1 number is" if asked == 1 else f"{asked} numbers are"
    print(f"{many} asked again and {len(kept)} keep their earlier answer. Nothing was sent.")
    if count:
        replies = "reply-1.json" if count == 1 else f"reply-1.json to reply-{count}.json"
        print(
            f"Next, have an AI follow {new / handoff.QUESTIONS}. It should write {replies} into "
            "the same folder."
        )
    print(f'Then run: veriquant check --finish "{new}"')
    return 0


def _answers(job: handoff.Job, folder: Path) -> check.Answers:
    missing = [path.name for path in job.replies if not path.is_file()]
    if missing and len(missing) == len(job.replies):
        raise ValueError(f"{folder} has no {job.replies[0].name}: nothing has been answered")
    if missing:
        print(f"note: no {', '.join(missing)}, so its numbers can't be proven", file=sys.stderr)
    given = [part for path in job.replies if path.is_file() for part in _replies(path)]
    return check.answers_from([job.kept, *given], job.memo.text)


def _finish(args: argparse.Namespace) -> int:
    job = handoff.load(args.finish)
    done = check.judge(job.memo, job.library, _answers(job, args.finish))
    kept = frozenset(figure["id"] for figure in job.kept["figures"])
    done = replace(done, kept=kept, after=Path(job.after).name)
    output = report.text(done, job.memo_path.name, "Answered without an API call.")
    # A long report is easier to read from a file, for a person and for an AI tool.
    job.report.write_text(output, encoding="utf-8", newline="\n")
    print(f"saved the report as {job.report}", file=sys.stderr)
    if job.memo_path.suffix.lower() == ".docx":
        marked = args.finish / f"{job.memo_path.stem}-checked.docx"
        found = report.word_comments(done)
        summary = report.word_summary(done)
        marked.write_bytes(with_comments(job.memo_data, job.memo_path, summary, found))
        print(f"saved a copy of your report with comments as {marked}", file=sys.stderr)
    if args.json:
        model = "not recorded: another AI tool answered"
        result = report.as_json(done, str(job.memo_path), job.memo_sha256, model, 0.0)
        return _show(done, json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    return _show(done, output)


def _ask_model(memo: str, path: Path, library: Library, llm: LLM) -> check.Answers:
    if check.requests(memo, library, llm):
        files = ", ".join([path.name, *(Path(source.path).name for source in library.sources)])
        print(
            f"Sending {files} to the Claude API. "
            "Do not use confidential files you are not allowed to share.",
            file=sys.stderr,
        )
    return check.ask(memo, library, llm)


def _save_request(path: Path, memo: str, library: Library, llm: LLM) -> int:
    """Write the body of the API call, or a list of them if the memo needs several."""
    requests = check.requests(memo, library, llm)
    if not requests:
        raise ValueError("the memo has no numbers to check, so there is no request")
    body = requests[0] if len(requests) == 1 else requests
    text = json.dumps(body, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    calls = "1 request" if len(requests) == 1 else f"{len(requests)} requests"
    print(f"wrote {calls} to {path}. Nothing was sent.", file=sys.stderr)
    return 0


def _replies(path: Path) -> list[object]:
    """The replies in a file: one or a list, as JSON, in a code fence or as the API sends it."""
    text = decode(path.read_bytes(), path).strip()
    if fenced := re.fullmatch(r"```(?:json)?\s*\n(.*)\n```", text, re.S):
        text = fenced[1]
    try:
        data = json.loads(text)
        items = data if isinstance(data, list) else [data]
        return [json.loads(_api_text(item)) if _is_api_reply(item) else item for item in items]
    except (json.JSONDecodeError, RecursionError) as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error


def _is_api_reply(item: object) -> bool:
    return isinstance(item, dict) and isinstance(item.get("content"), list)


def _api_text(item: dict[str, Any]) -> str:
    blocks = [block for block in item["content"] if isinstance(block, dict)]
    return "".join(str(block.get("text", "")) for block in blocks if block.get("type") == "text")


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


def _mcp(args: argparse.Namespace) -> int:
    from veriquant import mcp_server

    if args.setup:
        options = [] if args.max_cost == MAX_COST else ["--max-cost", str(args.max_cost)]
        options += [] if args.model == MODEL else ["--model", args.model]
        options += [] if args.effort == EFFORT else ["--effort", args.effort]
        options += ["--no-cache"] if args.no_cache else []
        print(mcp_server.setup_command(options))
        return 0
    cache = None if args.no_cache else CACHE_DIR
    server = mcp_server.build(LLM(args.model, args.effort, cache, max_cost=args.max_cost))
    server.run("stdio")
    return 0


def _dollars(text: str) -> float:
    value = float(text)
    if not 0 < value < 1000:
        raise ValueError(text)  # argparse turns this into a message; also refuses "nan"
    return value


def _add_model_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--model", default=MODEL, help="default: %(default)s")
    command.add_argument("--effort", default=EFFORT, help="default: %(default)s")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="veriquant",
        description="Checks every number in a report against the tables and text it came from.",
        epilog="See a result now, without any AI: veriquant check --example",
    )
    parser.add_argument("--version", action="version", version=f"veriquant {version('veriquant')}")
    # The commands without `help` are not listed. They are in docs/question-answering.md.
    commands = parser.add_subparsers(dest="command", required=True, metavar="{check,mcp}")

    command = commands.add_parser("data", description="download and verify FinQA")
    command.set_defaults(run=_data)

    command = commands.add_parser("ask", description="answer a question about one report")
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

    command = commands.add_parser(
        "check",
        help="check every number in a memo against its sources",
        description="Check every number in a memo against its sources. The memo and the sources "
        "are sent to the Claude API under your key. Replies are saved in ~/.veriquant/cache. "
        "With --prepare and --finish, another AI tool answers instead and no key is needed.",
        epilog="exit codes: 0 every number is proven, 1 the check did not finish, 2 bad arguments, "
        "3 nothing is wrong but something is not proven, 4 at least one number is wrong",
    )
    command.add_argument("memo", nargs="?", type=Path, help="the memo, a .docx, .md or .txt file")
    command.add_argument(
        "--source",
        action="append",
        default=[],
        metavar="[NAME=]FILE[#SHEET]",
        help="an .xlsx or .csv table, or a .txt or .md file; repeat it for each source",
    )
    command.add_argument("--units", choices=list(SCALES)[:4], help="for tables that state no unit")
    command.add_argument("--json", action="store_true", help="print JSON instead of a report")
    command.add_argument(
        "--example",
        action="store_true",
        help="check a sample with a reply written by hand; needs no key",
    )
    command.add_argument(
        "--max-cost", type=_dollars, default=MAX_COST, metavar="USD", help="default: %(default)s"
    )
    command.add_argument("--no-cache", action="store_true", help="do not save or reuse replies")
    files = command.add_mutually_exclusive_group()
    files.add_argument(
        "--save-request", type=Path, metavar="FILE", help="write the request to a file and stop"
    )
    files.add_argument(
        "--reply",
        type=Path,
        action="append",
        metavar="FILE",
        help="read the model's reply from a file instead of calling the API; may be repeated",
    )
    files.add_argument(
        "--prepare",
        type=Path,
        metavar="FOLDER",
        help="no key needed: write the questions to a new folder, for another AI to answer",
    )
    files.add_argument(
        "--again",
        type=Path,
        metavar="FOLDER",
        help="after an edit: prepare a new check that asks only about the numbers that the edit "
        "may have changed. Name the memo or the sources only if they are other files now",
    )
    files.add_argument(
        "--finish",
        type=Path,
        metavar="FOLDER",
        help="check the answers in a folder made with --prepare",
    )
    _add_model_options(command)
    command.set_defaults(run=_check, usage_error=command.error)

    command = commands.add_parser("eval", description="run and score the benchmark (calls the API)")
    command.add_argument("--split", choices=data.SPLITS, default="test")
    command.add_argument("--limit", type=int, help="use a seeded sample instead of every question")
    command.add_argument("--seed", type=int, default=0)
    command.add_argument("--workers", type=int, default=8)
    command.add_argument("--out", type=Path, default=Path("results"))
    _add_model_options(command)
    command.set_defaults(run=_eval)

    command = commands.add_parser(
        "score", description="score saved predictions again (no API calls)"
    )
    command.add_argument("--out", type=Path, default=Path("results"))
    command.set_defaults(run=_score)

    group = commands.add_parser("claims", description="build and score the claims test set")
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

    command = commands.add_parser("load", description="load the FinQA report pages into Postgres")
    command.set_defaults(run=_load)

    command = commands.add_parser("index", description="build the FAISS index of report pages")
    command.set_defaults(run=_index)

    command = commands.add_parser(
        "recall", description="measure how often retrieval finds the page"
    )
    command.add_argument("--out", type=Path, default=Path("results"))
    command.set_defaults(run=_recall)

    command = commands.add_parser("serve", description="run the HTTP API")
    command.add_argument("--host", default="127.0.0.1", help="default: %(default)s")
    command.add_argument("--port", type=int, default=8000, help="default: %(default)s")
    command.set_defaults(run=_serve)

    command = commands.add_parser(
        "mcp",
        help="offer the check to AI assistants such as Claude Code",
        description="Run an MCP server on stdin and stdout with one tool, check_numbers. It sends "
        "the files an assistant names (.csv, .txt, .md) to the Claude API under your key.",
    )
    command.add_argument("--setup", action="store_true", help="print how to connect Claude Code")
    command.add_argument(
        "--max-cost",
        type=_dollars,
        default=MAX_COST,
        metavar="USD",
        help="for all checks together until the server stops; the assistant cannot change it; "
        "default: %(default)s",
    )
    command.add_argument("--no-cache", action="store_true", help="do not save or reuse replies")
    _add_model_options(command)
    command.set_defaults(run=_mcp)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except (ValueError, OSError, anthropic.AnthropicError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
