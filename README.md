# VeriQuant

[![CI](https://github.com/anshulkaithakkal/veri-quant/actions/workflows/ci.yml/badge.svg)](https://github.com/anshulkaithakkal/veri-quant/actions/workflows/ci.yml)

Your AI wrote a report from your data. Are its numbers right?

VeriQuant checks every number in the report against the tables and text it came from. It shows the
source cell and the calculation behind each one it can prove, and lists each one it can't. It works
inside Claude Code and needs no API key.

```
WRONG (2): fix these

1. Line 7: "Operating cash flow was $41.5 million in the second quarter"
   Why:          the number is in the source, but the source gives it for "six months ended June 30, 2024".
   Source says:  "Net cash provided by operating activities was $41.5 million for the six months
                 ended June 30, 2024, compared with $36.2 million for the six months ended June 30, 2023."
```

This is shortened from a real run on [an invented company](examples/alder-freight), where every number
in the report is in the sources but three are described wrongly.

## Install

You need Python 3.11 or newer and Claude Code 2.1.292 or newer. In a terminal:

```
pip install git+https://github.com/anshulkaithakkal/veri-quant
claude plugin install veriquant --marketplace anshulkaithakkal/veri-quant
```

Start Claude Code in the folder with your files and ask:

> Check the numbers in report.docx against accounts.xlsx and notes.txt

The report is a Word file (`.docx`), or `.md` or `.txt`. For a Word file you also get a copy with a
comment on every number that is not proven. Your own file is never changed.

Sources are Excel workbooks (`.xlsx`, `.xlsm`) or `.csv` tables,
with row names in the first column, or `.txt` and `.md` text. For one sheet of a workbook, write
`accounts.xlsx#Income`. The result names the Excel cell of each figure, such as `Income!C5`.

To see a result without any AI, run `veriquant check --example`. It uses a reply written by hand.

**Your files go to the AI service you use.** Claude Code sends the report and its sources to
Anthropic, like any file it reads, and the check counts toward your plan's usage. Nothing goes to us.
Do not use files you are not allowed to share.

## After an edit

Change the report or the workbook as you like, then ask Claude to check it again. Only the numbers that
the edit may have changed go back to the AI, and the result starts with them:

| You change | Asked again |
|---|---|
| Only a figure in the report | Numbers in that sentence and the ones next to it |
| Words, a heading or a table label | Everything under the same heading |
| The title, the opening, or a sentence that may be about other figures ("excluding the Leeds shop") | Everything |
| A figure in a source | Numbers taken from a row with that name, or whose sentence names it. Also numbers from the same table, if their sentence says more than the row and column do, such as a reason or a comparison |
| A row name, title or note in a source | Numbers from that table, and those that share a word with the change |

Every other number keeps its earlier answer, and code compares it with the files again. Rankings such as
"the highest" are always asked again. One gap is known: a reason that rests on another table, in other
words than its row, can keep its earlier answer after that table changes. Without Claude Code, run `veriquant check --again FOLDER` with the
folder of the last check.

## How it works

1. Code finds every number in the report and gives every number in the sources an address.
2. A fresh AI agent, which has not seen your conversation, says where each number comes from and
   whether the report describes it rightly. It can only point at addresses.
3. Code reads those cells itself, redoes the calculation, and compares the value, unit, period and
   description. A number is proven only if the AI and the code agree.

## What the results mean

| Result | Meaning |
|---|---|
| **Proven** | The model found the source of the number and says the memo describes it rightly. Code read those cells itself, redid the calculation, and got the memo's number |
| **Wrong** | The model and code agree that the source shows something else, or describes the number differently. An error only in the last digit is listed separately |
| **Looks wrong** | The model found a problem that code could not confirm. Look at these first after the wrong ones |
| **Number matches, wording not confirmed** | The number is in the cell shown, and the model says that it fits. Code could not confirm the words around it. Compare the two, which takes a few seconds |
| **Can't prove** | Anything else: not in the sources, more than one reading, or a reply that code could not verify. Check these by hand |
| **Not checked** | Dates, forecasts, page numbers, links and amounts in words such as "doubled". Each is listed |

"Looks wrong" and "number matches" are parts of "can't prove" in the JSON counts. Every number in digits gets one of
these results. Numbers in words are listed as not checked, except for "one" and words that refer
back, such as "the two segments". Statements without a number are not listed.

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

## Why not just ask an AI to check it?

You can, and it works well. In our tests, a plain "check these briefs" request to a strong
model found 7 of 8 real mistakes and 57 of 60 planted ones. VeriQuant does not claim to find
more than that. It adds three things:

- **Every number is accounted for.** Code finds the numbers in the memo. One that the model
  skips is reported as can't prove, and one in words, such as "seven sites", as not checked.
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
two judges called wrong was marked proven. Mistakes usually come out as "looks wrong", not as wrong.
AI wrote the answer key. The answers came from Claude Code agents running Sonnet 5.6, which got the
same questions that the plugin's agent gets, word for word. With an API key the default model is
Haiku 5.5, which has not been measured on this test.
[How it was measured](results/check/accuracy.md)

These figures are from version 0.2.0. Versions 0.2.1 to 0.2.3 differ
in some rules. Run on the same saved answers, 0.2.2 proves six more correct numbers in the final test and no wrong one, and 0.2.3 another six, one of them not labeled. That is a check for damage and
not a new accuracy result.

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
- **Management reports work, but leave a lot to check by hand.** VeriQuant knows columns such as
  Actual, Budget, Variance, Last year and Year to date. On twelve invented reports it had not seen, none
  of the 60 planted mistakes was proven and no correct number was called wrong, but only 55% of the
  correct numbers were proven (177 of 324). On the last three, 0.2.3 proved 75%. The target was 80%.
  [Details](results/check/accuracy.md#management-reports-version-021)
- **Excel formulas are not calculated.** VeriQuant reads the results that Excel saved. It refuses a
  workbook with formulas that were never calculated, so open and save it in Excel first. Hidden
  sheets are not read, and the report says so.
- **PDF files are not read.** A page copied out of a PDF works as a `.txt` file.
- **In a Word file, only paragraphs and tables are read.** If a header, footnote, text box, formula
  or chart has figures, the result says so and does not count as fully proven. A file with tracked changes is
  refused until you accept or reject them.
- **English only,** with numbers written like 1,234.5. Ranges such as 10-15% are not read and
  come out as can't prove. The memo and sources together can have 200,000 characters.
- **Never tested on confidential or live client work.**

## Without the plugin

**With another AI coding tool.** Any tool that can run a command and write files can do the check. Put
this into its instructions, such as `AGENTS.md`:

```
To check the numbers in a report, run
  veriquant check --prepare NEW_FOLDER report.md --source data.csv
Have a fresh agent, not the one that wrote the report, follow NEW_FOLDER/questions.md. Then run
  veriquant check --finish NEW_FOLDER
and show me every number that is not proven.
```

Only Claude has been tested this way.

**With an Anthropic API key.** One command does everything:

```
veriquant check memo.md --source income.csv --source page14.txt
```

The memo and its sources are sent to the Claude API under your key. Anthropic describes
[how long it keeps API data](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention).
To set up a key, run `ant auth login`
([install the CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)),
set `ANTHROPIC_API_KEY`, or put `ANTHROPIC_API_KEY=...` in `.veriquant/.env` in your home
folder. A `.env` file in the current folder works too. A check stops calling the API once it has
spent $0.50, or what you set with `--max-cost`. Replies are saved in `.veriquant/cache` in your home
folder, so repeating a check costs nothing. `--no-cache` turns that off.

`--save-request` writes the exact API request to a file and sends nothing, and `--reply` reads the
answer from a file. Give the same `--source` files in the same order both times.

**This route has not been tested with a real key yet.**

**As an MCP server, with an API key.** `veriquant mcp` runs a
[Model Context Protocol](https://modelcontextprotocol.io) server on your computer with one tool,
`check_numbers`. Install it with
`pip install "veriquant[mcp] @ git+https://github.com/anshulkaithakkal/veri-quant"`. Then
`veriquant mcp --setup` prints the line that connects Claude Code. The assistant gives the full paths
of the sources, and either the memo's text or its path. It cannot type in source data, because it
could then prove its own mistakes.

Each check sends the memo and sources to the Claude API under your key. All checks together stop
at $0.50 until the server restarts. Only you can change that, with
`veriquant mcp --setup --max-cost 2`, which prints a line with the new limit.

The result tells the assistant to call only proven numbers verified, and a check that did not
finish is an error. This makes a false "verified" harder, but it cannot stop an assistant from
ignoring the rule.

## Asking questions

VeriQuant can also answer a question about a report, and declines when it cannot back up the answer.
That was version 0.1: see [how it works and its benchmark results](docs/question-answering.md).

## Code

| Step | Module |
|---|---|
| Find and number every figure in the memo | `memo.py` |
| Read the sources and give every figure in them an address | `source.py`, `library.py` |
| Write the questions to a folder and read the answers | `handoff.py` |
| Or ask the API where each number comes from, in one call per 15 figures | `check.py`, `llm.py` |
| Read those cells, redo the calculation and compare, without `eval` | `calculate.py`, `compare.py` |
| Look for a year, name or scope that does not fit | `describe.py`, `periods.py` |
| Look for another figure that fits the memo's words better | `match.py` |
| Write the report | `report.py`, `mcp_server.py` |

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
