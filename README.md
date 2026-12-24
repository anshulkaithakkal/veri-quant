# VeriQuant

Numerical question answering over financial reports, where the language model
never does the arithmetic. The model writes a short program, VeriQuant executes
and checks it, and the system declines to answer when a check fails.

Questions and reports come from [FinQA](https://github.com/czyssrs/FinQA).

**Status:** in development. The dataset loader works; the program executor is next.

## Setup

Requires Python 3.11 or newer.

```
python -m venv .venv
.venv/bin/pip install -e ".[dev]"      # Windows: .venv\Scripts\pip
```

With the environment activated:

```
veriquant data     # download FinQA (14 MB, checksum verified)
pytest
```

## License

MIT. FinQA is distributed separately under its own MIT license.
