# Baseline: how version 0.1.1 does on the claims

The question: when a real number from the report is used in the wrong place, does today's
method notice? "Today's method" is the README's "Program, verified and cross-checked". It
works out its own answer to the question, and the claim is marked **proven** if the two
match, **wrong** if they differ, and **can't prove** if the method declines to answer.

Rebuild every number here from the saved replies, without an API key:

```
veriquant claims score
```

## What was scored

[counts.json](counts.json) has the test set: 611 claims from 300 FinQA dev questions, 297
true and 314 false. A false claim is FinQA's own calculation with one number read from the
cell next to the right one.

**Only 200 of the 300 questions are scored: 199 true claims and 208 false ones.** Their
replies were already saved. The API key was rejected on 26 December 2026, so the other 100
questions, with 204 claims, have no reply yet. The 200 are the first 200 of the same seeded
order, not a selection.

**No person has checked the labels.** They come from FinQA and from code. Two AI judges read 50
of them and mostly agree, see [hand-check.md](hand-check.md).

## Today's rule

The number matches within 1%, and for questions about percentages also at 100 times or a
hundredth of it. Brackets show 95% intervals.

| Claims | Number | Marked proven | Marked wrong | Can't prove |
|---|---|---|---|---|
| True | 199 | 144 = 72.4% (65.8% to 78.1%) | 32 = 16.1% (11.6% to 21.8%) | 23 = 11.6% (7.8% to 16.7%) |
| True, minus FinQA answers judged wrong | 181 | 143 = 79.0% (72.5% to 84.3%) | 15 = 8.3% (5.1% to 13.2%) | 23 = 12.7% (8.6% to 18.3%) |
| True, question also has a false claim | 128 | 94 = 73.4% (65.2% to 80.3%) | 22 = 17.2% (11.6% to 24.7%) | 12 = 9.4% (5.4% to 15.7%) |
| False, all | 208 | 1 = 0.5% (0.1% to 2.7%) | 187 = 89.9% (85.1% to 93.3%) | 20 = 9.6% (6.3% to 14.4%) |
| False, wrong row | 125 | 0 = 0.0% (0.0% to 3.0%) | 114 = 91.2% (84.9% to 95.0%) | 11 = 8.8% (5.0% to 15.1%) |
| False, wrong year | 55 | 0 = 0.0% (0.0% to 6.5%) | 48 = 87.3% (76.0% to 93.7%) | 7 = 12.7% (6.3% to 24.0%) |
| False, wrong column | 28 | 1 = 3.6% (0.6% to 17.7%) | 25 = 89.3% (72.8% to 96.3%) | 2 = 7.1% (2.0% to 22.6%) |

## Strict rule

The number must match at the digits written, in the same unit. This rule was fixed before
any score was seen.

| Claims | Number | Marked proven | Marked wrong | Can't prove |
|---|---|---|---|---|
| True | 199 | 138 = 69.3% (62.6% to 75.3%) | 38 = 19.1% (14.2% to 25.1%) | 23 = 11.6% (7.8% to 16.7%) |
| True, minus FinQA answers judged wrong | 181 | 138 = 76.2% (69.5% to 81.9%) | 20 = 11.0% (7.3% to 16.5%) | 23 = 12.7% (8.6% to 18.3%) |
| True, question also has a false claim | 128 | 91 = 71.1% (62.7% to 78.2%) | 25 = 19.5% (13.6% to 27.2%) | 12 = 9.4% (5.4% to 15.7%) |
| False, all | 208 | 1 = 0.5% (0.1% to 2.7%) | 187 = 89.9% (85.1% to 93.3%) | 20 = 9.6% (6.3% to 14.4%) |
| False, wrong row | 125 | 0 = 0.0% (0.0% to 3.0%) | 114 = 91.2% (84.9% to 95.0%) | 11 = 8.8% (5.0% to 15.1%) |
| False, wrong year | 55 | 0 = 0.0% (0.0% to 6.5%) | 48 = 87.3% (76.0% to 93.7%) | 7 = 12.7% (6.3% to 24.0%) |
| False, wrong column | 28 | 1 = 3.6% (0.6% to 17.7%) | 25 = 89.3% (72.8% to 96.3%) | 2 = 7.1% (2.0% to 22.6%) |

The strict rule raises six more false alarms and catches no more false claims, because the
false claims here are never close to the truth. It still matters. The loose rule called one
true claim proven although the model's program had added 1 to the right figure.

## Why true claims were marked wrong

**These causes are AI judgement: one reader, not checked by a person.** Each one is in
[false-alarms.jsonl](false-alarms.jsonl) with its reason.

- **bad_finqa_answer**: the report contradicts FinQA's answer, so the claim is not true and
  the flag was right
- **unit_or_sign**: the same figure in another unit, or with the opposite sign
- **wrong_row**, **wrong_year**: the model took a real number from the wrong place
- **other_wrong_figure**: the model's figure is wrong for another reason
- **other**: the question or the report supports both answers

Today's rule:

| Cause | False alarms |
|---|---|
| bad_finqa_answer | 17 |
| unit_or_sign | 5 |
| wrong_row | 0 |
| wrong_year | 0 |
| other_wrong_figure | 1 |
| other | 9 |

Strict rule:

| Cause | False alarms |
|---|---|
| bad_finqa_answer | 18 |
| unit_or_sign | 8 |
| wrong_row | 0 |
| wrong_year | 0 |
| other_wrong_figure | 2 |
| other | 10 |

- **About half of the false alarms (17 of 32 under today's rule) come from bad FinQA answers.**
- **None of them is the model reading a wrong row or year.** The model may still make that
  mistake where it declined to answer; those 23 claims were not read.
- The one false claim marked proven looks like a FinQA mistake too. For a return "from 2001
  to 2005" FinQA stops at January 1, 2005, and the swapped number is December 31, 2005.

## How often a "wrong" flag would be right

This depends on how many claims are false in real use, which nobody has measured. The test
set's own share, about half, is made up. The ranges combine the ends of both 95% intervals,
so they are wider than 95%.

Today's rule:

| If this share of claims were false | All true claims | Minus FinQA answers judged wrong |
|---|---|---|
| 5% | 23% (17% to 30%) | 36% (25% to 49%) |
| 10% | 38% (30% to 47%) | 55% (42% to 67%) |
| 50% | 85% (80% to 89%) | 92% (87% to 95%) |

Strict rule:

| If this share of claims were false | All true claims | Minus FinQA answers judged wrong |
|---|---|---|
| 5% | 20% (15% to 26%) | 30% (21% to 40%) |
| 10% | 34% (27% to 42%) | 47% (36% to 59%) |
| 50% | 82% (77% to 87%) | 89% (84% to 93%) |

The last column leaves out the true claims judged to be FinQA mistakes. The judge read only
claims that were marked wrong at least once, so it flatters the method somewhat.

## Limits

- **The false claims are synthetic.** A random neighbouring cell often gives an answer that
  is obviously off. A real mistake tends to look right, and may fool the checker for the
  same reason it fooled the writer. These scores can rank two methods and show that one is
  bad. They cannot say how many real errors would be caught.
- **Only numbers in the table are swapped.** For 72 of the 300 questions no number in the
  calculation is a table figure, so they get no false claim.
- **The false claims are not independent.** One question can give two, both judged by the
  same reply, so the real uncertainty is larger than the intervals show.
- **Units and signs are not tested.** FinQA itself is inconsistent about both.
- `dev200/run.json` prices every reply as if it were new. These were all saved, so this
  baseline cost nothing.
