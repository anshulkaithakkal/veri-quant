# Right numbers, wrong words

Alder Freight is an invented company. `memo.md` summarizes its quarter from two tables and a page of
text. Every number in the memo is in the sources, to the last digit. Three of them are described
wrongly:

- contract revenue of one segment is given as the whole company's
- six months of operating cash flow are given as one quarter's
- average net debt is given as the balance at the end of June

From this folder, without an API key:

```
veriquant check memo.md --source income.csv --source segments.csv --source page.txt --reply reply.json
```

It prints `report.txt` and exits with 4, because something is wrong.

`reply.json` was written by hand to show what the check does with a good reply. No model wrote it, so
it says nothing about how often a model finds such mistakes. Leave out `--reply reply.json` to ask
the model, which needs a key and costs money.
