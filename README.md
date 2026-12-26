# VeriQuant

[![CI](https://github.com/anshulkaithakkal/veri-quant/actions/workflows/ci.yml/badge.svg)](https://github.com/anshulkaithakkal/veri-quant/actions/workflows/ci.yml)

Checks every number in a finance memo against the tables and text it came from, and shows
the source cell and the calculation behind each one it can prove.

```
1. Line 4: "Operating income was $47.4 million"
   Source gives: $52.6 million
   Cell:         income > Operating income > 2024 = 52.6 (USD in millions)
   Likely cause: 47.4 is the 2023 figure for Operating income.
```

## The first minute

Requires Python 3.11 or newer. VeriQuant is not on PyPI, so install it from GitHub:

```
pip install git+https://github.com/anshulkaithakkal/veri-quant
veriquant check --example
```

The example needs no key and sends nothing. It checks a short invented memo, using a reply
that was written by hand and not by a model.

**Your own memo.** The memo and its sources are sent to the Claude API under your key. Do not
use files you are not allowed to share. Anthropic describes
[how long it keeps API data](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention).
Nothing goes to us. To set up a key, run `ant auth login`
([install the CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)),
set `ANTHROPIC_API_KEY`, or put `ANTHROPIC_API_KEY=...` in `.veriquant/.env` in your home
folder. A `.env` file in the current folder works too. Then:

```
veriquant check memo.md --source income.csv --source page14.txt
```

The memo is a `.md` or `.txt` file. Sources are `.csv` tables, with row names in the first
column, or `.txt` and `.md` text. Repeat `--source` for each one. A check stops calling the API
once it has spent $0.50, or what you set with `--max-cost`. The report ends with the cost.

**From Claude Code.** This adds a tool called `check_numbers`:

```
pip install "veriquant[mcp] @ git+https://github.com/anshulkaithakkal/veri-quant"
veriquant mcp --setup
```

The second command prints a `claude mcp add ...` line for you to run. See
[For AI assistants](#for-ai-assistants).

## What the results mean

| Result | Meaning |
|---|---|
| **Proven** | The model found the source of the number and says the memo describes it rightly. Code read those cells itself, redid the calculation, and got the memo's number |
| **Wrong** | The model and code agree that the source shows something else, or describes the number differently. An error only in the last digit is listed separately |
| **Looks wrong** | The model found a problem that code could not confirm. Look at these first after the wrong ones |
| **Can't prove** | Anything else: not in the sources, more than one reading, or a reply that code could not verify. Check these by hand |
| **Not checked** | Dates, forecasts, page numbers, links and amounts in words such as "doubled". Each is listed |

"Looks wrong" is part of "can't prove" in the counts. Every number in the memo gets one of these
results, so none is skipped silently. Statements without a number are not listed.

A proven number may carry a **note**, for example that the source's row also covers "other
locations". If a table states no unit, but all of the memo's figures from it point to the same
one, VeriQuant assumes that unit and says so near the top. Confirm it with `--units`.

| Exit code | Meaning |
|---|---|
| 0 | Every number is proven, and there was at least one. Only dates, references, links and the like may be left unchecked |
| 1 | The check did not finish, for example because of a missing file or key |
| 2 | Wrong command-line options |
| 3 | Nothing is wrong, but something is not proven, a unit is assumed, a forecast or an amount in words was not checked, or there was no number |
| 4 | At least one number is wrong |

`--json` prints the same results for a program.

[examples/alder-freight](examples/alder-freight) has a memo in which every number is in the
sources but three are described wrongly, such as six months of cash flow given as one quarter's.

## Why not just ask an AI to check it?

You can, and it works well. In our tests, a plain "check these briefs" request to a strong
model found 7 of 8 real mistakes and 57 of 60 planted ones. VeriQuant does not claim to find
more than that. It adds three things:

- **Every number is accounted for.** Code finds the numbers in the memo. One that the model
  skips is reported as can't prove.
- **Each proven number shows its evidence.** You see the source cell or sentence and the
  calculation, so you can check it yourself.
- **Code checks the number and the math.** The model only points to cells. Code reads them, does
  the arithmetic and compares, so the model's word alone never makes a number proven. Code also
  catches many wrong descriptions, such as the wrong row or quarter, but not all of them.

## Accuracy of `check`

In the final test, on briefs that were not used for tuning:

| | Result | Target |
|---|---|---|
| Wrong numbers marked proven, where both judges agree | **0 of 50** (10 real, 40 planted) | 0 real, at most 5% of planted |
| Correct numbers called wrong | **0 of 379** | at most 8% |
| Correct numbers proven | **60%** (228 of 379) | at least 70%, **missed** |
| Numbers left to check by hand in AI-written briefs | **46%** (160 of 347) | at most 30%, **missed** |

So it is careful, and it still leaves a lot of reading. These are small samples, and 0 of 50 does not
mean never: the 50 numbers come from 33 separate mistakes, and one more number that only one of the
two judges called wrong was marked proven. Mistakes usually come out as "looks wrong", not as wrong. Claude Code agents running Sonnet 5.6 stood in for the API, and AI wrote the answer
key. The default model, Haiku 5.5, has not been measured on this test.
[How it was measured](results/check/accuracy.md)

## Limits

- **Claude picks the cells and can pick the wrong one.** Proven means that the memo matches those
  cells. It does not mean that the source is right. Compare the cells for any number that matters.
- **A wrong description can still pass.** Code compares the memo's words with the row, column,
  period and table of the cell, and with the cells around it. Some mistakes need a reader:
  - "this year" in a memo that gives no date anywhere, which VeriQuant takes to mean the latest
    year in the source
  - a sum called a total that leaves a part out
  - a segment's figure from a table whose title and headings do not name the segment
  - "held at 27.5%" when the number is right but it fell to that level
  - two names around one "and", as in "$3 million of interest and $5 million of tax"
- **A right description can come out as can't prove.** When code cannot tell which row, column or
  period a figure belongs to, or another figure fits the memo's words better, it does not guess.
- **An assumed unit can be wrong.** Confirm it before you rely on those numbers.
- **Sources are CSV and text files only.** PDF, Excel and Word files are not read. A page copied
  out of a PDF works as a `.txt` file.
- **English only,** with numbers written like 1,234.5. Ranges such as 10-15% are not read and
  come out as can't prove. The memo and sources together can have 200,000 characters.
- **Never tested on confidential or live client work.**
- **Tested so far with stand-ins.** Claude agents answered in place of the API call. The current
  prompt has not been run through the API.

## Without an API call

`--save-request` writes the exact request to a file and sends nothing. `--reply` reads the
model's answer from a file, so you can see what would be sent, or get the reply in another way:

```
veriquant check memo.md --source income.csv --save-request request.json
veriquant check memo.md --source income.csv --reply reply.json
```

Give the same `--source` files in the same order both times. In another order, the answers point to
the wrong places, and most numbers come out as can't prove.

A long memo needs several requests, which are saved as a list. Give one `--reply` for each
answer, or one file with a list of them. Code checks these replies like any other.

Replies from the API are saved in `.veriquant/cache` in your home folder, so repeating a check
costs nothing. `--no-cache` turns that off.

## For AI assistants

`veriquant mcp` runs a [Model Context Protocol](https://modelcontextprotocol.io) server on your
computer with one tool, `check_numbers`. The assistant gives the full paths of the sources, and
either the memo's text or its path. It cannot type in source data, because it could then prove its
own mistakes.

Each check sends the memo and sources to the Claude API under your key. All checks together stop
at $0.50 until the server restarts. Only you can change that, with
`veriquant mcp --setup --max-cost 2`, which prints a line with the new limit.

The result tells the assistant to call only proven numbers verified, and a check that did not
finish is an error. This makes a false "verified" harder, but it cannot stop an assistant from
ignoring the rule.

## Asking questions

VeriQuant began as a tool that answers a question about a financial report, and declines when it
cannot back up the answer. The model writes a short program, and VeriQuant checks that every
number in it comes from the report and then runs it:

```
$ veriquant ask "what is the net change in net revenue during 2015?" --page ETR/2016/page_23.pdf
program: subtract(5829, 5735)
answer:  94.0
```

The first question about a FinQA page downloads the test set (14 MB). To ask about your own
table, with row names in the first column:

```
veriquant ask "What was the net margin in 2019?" --table income.csv --cross-check
```

`--text` adds a text file with the rest of the report. The exit code is 3 when VeriQuant declines
to answer.

### Results of version 0.1.0: question answering, not checking

All 1147 questions of the [FinQA](https://github.com/czyssrs/FinQA) test set, with
Claude Haiku 5.5. The run cost $0.64. Brackets show 95% intervals.

| System | Wrong answers | Accuracy | Coverage | Accuracy when answering |
|---|---|---|---|---|
| Direct answer | 19.6% (17.4% to 22.0%) | 77.1% (74.5% to 79.4%) | 96.7% (95.5% to 97.6%) | 79.7% (77.2% to 82.0%) |
| Program, not verified | 18.0% (15.9% to 20.4%) | 77.6% (75.1% to 79.9%) | 95.6% (94.3% to 96.7%) | 81.1% (78.7% to 83.3%) |
| Program, verified | 17.9% (15.8% to 20.2%) | 77.5% (75.0% to 79.8%) | 95.4% (94.0% to 96.5%) | 81.3% (78.8% to 83.5%) |
| Program, verified and cross-checked | 14.3% (12.4% to 16.4%) | 74.6% (72.0% to 77.1%) | 88.9% (87.0% to 90.6%) | 83.9% (81.5% to 86.0%) |

- **Checking the numbers barely matters with this model.** The verifier rejected 7
  programs in 1147. Haiku 5.5 almost never makes up a number, and it is good at
  arithmetic, so running a program is only slightly better than asking for the answer.
- **The cross-check does help.** It asks for the answer directly as well, and declines
  if the two differ. It withheld 74 answers, of which 41 were wrong. The price is a
  second model call and 33 correct answers lost.
- **Many of the remaining errors are not calculation errors.** In a sample of 40
  ([results/errors.md](results/errors.md)), 15 had a recorded answer that does not fit
  the question, 10 differed only in unit or scale and 1 only in sign. The other 14
  used a different figure or reading. These labels are judgement calls, but they
  suggest the true error rate is lower than the table shows, for every row.

An answer counts as correct within 1% of FinQA's. FinQA writes some percentages as 0.05
and others as 5, so for questions about percentages either form is accepted. The prompts
and the cross-check were settled on FinQA's dev split before the test set was run.

`veriquant score` recomputes the table from the saved model output in `results/`,
without an API key. Run it from a clone of this repository.

### Finding the right page

How often a search finds the right page among 380, over the same questions:

| Search | Right page first | In the top 5 |
|---|---|---|
| All pages | 54.3% | 81.4% |
| Only the right company and year | 96.6% | 100.0% |

Many FinQA questions do not name the company, so the API asks for it. The benchmark
above uses the page FinQA supplies, not retrieval.

### HTTP API

```
docker compose up --build
curl --json '{"question": "what is the net change in net revenue during 2015?", "page_id": "ETR/2016/page_23.pdf"}' localhost:8000/ask
```

`compose.yaml` passes `ANTHROPIC_API_KEY` from your environment or a `.env` file.

| Endpoint | Purpose |
|---|---|
| `POST /ask` | Answer or decline a question about a page, or a company and year |
| `GET /search` | Find candidate pages |
| `GET /answers/{id}` | Look up a logged answer |
| `GET /health` | Check the database connection |

Interactive documentation is at `localhost:8000/docs`. The API has no login and every
question costs money, so it listens on your own machine only.

## How it works

A check:

| Step | Module |
|---|---|
| Find and number every figure in the memo | `memo.py` |
| Read the sources and give every figure in them an address | `source.py`, `library.py` |
| Ask the model where each number comes from, in one call per 15 figures | `check.py`, `llm.py` |
| Read those cells, redo the calculation and compare, without `eval` | `calculate.py`, `compare.py` |
| Look for a year, name or scope that does not fit | `describe.py`, `periods.py` |
| Look for another figure that fits the memo's words better | `match.py` |
| Write the report | `report.py`, `mcp_server.py` |

An answer to a question:

| Step | Module |
|---|---|
| Find the report page (local embeddings, FAISS) | `retrieve.py` |
| Ask the model for a program | `generate.py`, `llm.py` |
| Check it: known operations, no invented numbers or constants | `verify.py` |
| Run it, without `eval` | `dsl.py` |
| Log the question, program and result (Postgres) | `store.py`, `api.py` |

Programs use FinQA's own language: `add`, `subtract`, `multiply`, `divide`, `exp`,
`greater` and four table operations. The executor reproduces all 1147 gold answers.

### Limits of question answering

- The verifier knows that a number is in the report, not that it is the right one. The
  wrong row or year passes.
- Row names that contain brackets cannot be used in table operations. This cost 4
  answers on the test set.
- Only one model has been measured. A weaker one may invent more numbers.
- The cross-check is available on the command line but not in the API.

## Development

```
git clone https://github.com/anshulkaithakkal/veri-quant
cd veri-quant
pip install -e ".[dev]"
veriquant data
ruff check . && ruff format --check . && pytest
```

The Postgres tests need `TEST_DATABASE_URL` and are skipped without it. To repeat the
whole benchmark, run `veriquant eval`; replies are cached in `~/.veriquant`.

## License

MIT. FinQA is distributed separately under its own MIT license.
