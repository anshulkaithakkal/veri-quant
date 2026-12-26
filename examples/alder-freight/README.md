# Right numbers, wrong words

Alder Freight is an invented company. `memo.md` summarizes its quarter from two tables and a page of
text. Every number in the memo is in the sources, to the last digit. Three of them are described
wrongly:

- contract revenue of one segment is given as the whole company's
- six months of operating cash flow are given as one quarter's
- average net debt is given as the balance at the end of June

With the Claude Code plugin, open Claude Code in this folder and ask it to check `memo.md` against
the other files. Or replay a saved answer, without any AI:

```
veriquant check memo.md --source income.csv --source segments.csv --source page.txt --reply reply.json
```

It prints `report.txt` and exits with 4, because something is wrong. Two of the three mistakes come
out as wrong, and the first as "looks wrong".

`reply.json` is the real answer of the plugin's agent (Claude Sonnet 5.6) on 26 December 2026. It is
one run of a small example, so it says little about how often such mistakes are found: see
[the accuracy page](../../results/check/accuracy.md). Another run can give another result.
