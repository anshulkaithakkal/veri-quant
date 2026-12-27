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

This is shortened from a real run on [an invented company](https://github.com/anshulkaithakkal/veri-quant/tree/main/examples/alder-freight), where every number
in the report is in the sources but three are described wrongly.

## Install

You need [Claude Code](https://code.claude.com/docs/en/quickstart) 2.1.292 or newer. In a terminal, with
[uv](https://docs.astral.sh/uv/getting-started/installation/), which also gets Python if you have none:

```
uv tool install veriquant
claude plugin install veriquant --marketplace anshulkaithakkal/veri-quant
```

Or replace the first line with `pip install veriquant`, if you have Python 3.11 or newer. If
`veriquant --version` is then not found, run `uv tool update-shell` and open a new terminal.

To see a result now, without any AI, run `veriquant check --example`.

## Check a report

Start Claude Code in the folder with your files and ask:

> Check the numbers in report.docx against accounts.xlsx

No report at hand? Use this invented one: [report.docx](https://github.com/anshulkaithakkal/veri-quant/raw/main/examples/marlow-outdoor/report.docx) and
[accounts.xlsx](https://github.com/anshulkaithakkal/veri-quant/raw/main/examples/marlow-outdoor/accounts.xlsx). Three of its numbers are wrong.

- **The report** is a Word file (`.docx`), or `.md` or `.txt`. For a Word file you also get a copy with a comment on
  every number that is not proven. Your own file is never changed.
- **The sources** are Excel workbooks (`.xlsx`, `.xlsm`), `.csv` tables, or text (`.txt`, `.md`). PDF files are not read.

After an edit, ask Claude to check it again. Only the numbers that the edit may have changed are asked again.

**Your files go to the AI service you use.** Claude Code sends the report and its sources to Anthropic, like
any file it reads, and the check counts toward your plan's usage. Nothing goes to us. Do not use files that you are
not allowed to share.

## What the results mean

| Result | What to do |
|---|---|
| **Wrong** | Fix it. The source shows something else, or describes the number differently |
| **Looks wrong** | Look at it next. The AI found a problem that code could not confirm |
| **Number matches, wording not confirmed** | Compare the words with the cell shown, which takes a few seconds |
| **Can't prove** | Check it by hand. It is not in the sources, or can be read in more than one way |
| **Proven** | Code read the cells, redid the calculation and got the report's number, and the AI says the words fit |
| **Not checked** | Dates, forecasts and amounts in words such as "doubled". Each is listed |

If a table states no unit, VeriQuant may assume one and says so near the top. Confirm it.

## How far to trust it

This is a beta. It has been tested on public filings and invented reports, and never on confidential or live client work.

| Final test, version 0.2.0 | Result | Target |
|---|---|---|
| Wrong numbers marked proven | **0 of 50** | 0 real ones, at most 5% of planted ones |
| Correct numbers called wrong | **0 of 379** | at most 8% |
| Correct numbers proven | **60%** | at least 70%, **missed** |

One more number, which only one of the two judges called wrong, was marked proven. On twelve invented monthly reports, 0 of 60 planted mistakes were marked proven, and 55% of the correct numbers
were proven. On the newest three it was 75%, and the target was 80%, so expect to check some numbers by hand.

- **Proven means that the report matches those cells.** It does not mean that the source is right. The AI picks the
  cells and can pick the wrong one, so compare them for any number that matters.
- **A wrong description can still pass,** for example a total that leaves a part out.
- **English only,** with numbers written like 1,234.5.

[All limits](https://github.com/anshulkaithakkal/veri-quant/blob/main/docs/check.md#limits) and [how it was measured](https://github.com/anshulkaithakkal/veri-quant/blob/main/results/check/accuracy.md)

## More

- [How it works, exit codes, other AI tools and the API](https://github.com/anshulkaithakkal/veri-quant/blob/main/docs/check.md)
- [Asking questions about a report](https://github.com/anshulkaithakkal/veri-quant/blob/main/docs/question-answering.md), the first part of VeriQuant
- [Report a problem](https://github.com/anshulkaithakkal/veri-quant/issues). Please do not post confidential figures.

## License

MIT
