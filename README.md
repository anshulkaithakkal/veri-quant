# VeriQuant

[![CI](https://github.com/anshulkaithakkal/veri-quant/actions/workflows/ci.yml/badge.svg)](https://github.com/anshulkaithakkal/veri-quant/actions/workflows/ci.yml)

Answers numerical questions about financial reports, and declines when it cannot
back up the answer.

The language model never does the arithmetic. It writes a short program, VeriQuant
checks that every number in it comes from the report, and then runs it:

```
$ veriquant ask "what is the net change in net revenue during 2015?" --page ETR/2016/page_23.pdf
program: subtract(5829, 5735)
answer:  94.0
```

Every answer comes with the calculation behind it, so it can be checked by hand.

## Results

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

### Retrieval

How often a search finds the right page among 380, over the same questions:

| Search | Right page first | In the top 5 |
|---|---|---|
| All pages | 54.3% | 81.4% |
| Only the right company and year | 96.6% | 100.0% |

Many FinQA questions do not name the company, so the API asks for it. The benchmark
above uses the page FinQA supplies, not retrieval.

## Quick start

Requires Python 3.11 or newer.

```
pip install git+https://github.com/anshulkaithakkal/veri-quant
```

Asking questions needs access to the Claude API. Run `ant auth login`
([install the CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)),
set `ANTHROPIC_API_KEY`, or put `ANTHROPIC_API_KEY=...` in `.veriquant/.env` in your home
folder. A `.env` file in the current folder works too.

Then, from any folder:

```
veriquant ask "what is the net change in net revenue during 2015?" --page ETR/2016/page_23.pdf
```

The first question about a FinQA page downloads the test set (14 MB).

Ask about your own table, with row names in the first column:

```
veriquant ask "What was the net margin in 2019?" --table income.csv --cross-check
```

`--text` adds a text file with the rest of the report. The exit code is 3 when
VeriQuant declines to answer.

## HTTP API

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

| Step | Module |
|---|---|
| Find the report page (local embeddings, FAISS) | `retrieve.py` |
| Ask the model for a program | `generate.py`, `llm.py` |
| Check it: known operations, no invented numbers or constants | `verify.py` |
| Run it, without `eval` | `dsl.py` |
| Log the question, program and result (Postgres) | `store.py`, `api.py` |

Programs use FinQA's own language: `add`, `subtract`, `multiply`, `divide`, `exp`,
`greater` and four table operations. The executor reproduces all 1147 gold answers.

## Limitations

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
