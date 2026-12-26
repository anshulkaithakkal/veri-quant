# A monthly report and its Excel workbook

Marlow Outdoor is an invented company. `report.md` is the one-page report for November, and
`accounts.xlsx` has the management accounts: actual, budget, variance, last year and year to date.
Three numbers in the report are wrong:

- Online revenue of £946k, with two digits swapped
- the EBITDA variance of (114) in the table
- year-to-date revenue of £45.8m, which is the budget

`report.docx` is the same report in Word. Check that one to get a copy with comments back.

With the Claude Code plugin, open Claude Code in this folder and ask it to check `report.md` against
`accounts.xlsx`. Or replay a saved answer, without any AI:

```
veriquant check report.md --source accounts.xlsx --reply reply.json
```

It prints `report.txt` and exits with 4, because something is wrong. All three mistakes are flagged,
the third as "looks wrong". It also calls "212 people" wrong, because the workbook counts full-time
equivalents. The Cash sheet does not say that it is in thousands, so VeriQuant says that it assumed so.

`reply.json` is the real answer of the plugin's agent (Claude Sonnet 5.6) on 26 December 2026. This
report was used to write the rules for such tables, so other reports will leave more to check by hand.
