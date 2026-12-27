# Accuracy of `veriquant check`

Measured on 26 December 2026 with version 0.2.0 (code at commit 39a366d), before release.

**In short:** in the final test, no number that both judges called wrong was marked proven, and no
correct number was called wrong. One number that only one judge called wrong was marked proven. Only
60% of the correct numbers were proven, which is under the 70% we aimed for, so a reader still has to
check 46% of the numbers by hand.

## Read this first

- **The Claude API was not used.** `--save-request` wrote each request to a file, Claude Code agents
  running Sonnet 5.6 answered it, and `--reply` ran the answers through the released code. One
  agent answered several requests, for more than one brief, in the same session. API results can differ.
- **The default model was not measured.** `check` uses Haiku 5.5 unless you choose another with `--model`.
- **AI made the answer key.** Two judges, Sonnet 5.6 and Opus 5.6, labeled the numbers in the briefs
  separately, and only numbers on which both agree are counted. A mistake that both missed is not in
  these results. No person has checked the labels.
- **The samples are small.** The 10 real wrong numbers in the final test come from 5 separate mistakes,
  and the 40 planted ones from 28. The intervals below treat them as independent, so they are too narrow.
- **The kinds of mistake were known.** The real mistakes in all twelve companies' briefs were read before
  the checker was built, and it was designed to catch mistakes of those kinds.

## The final test

The sources are pages from public company filings in the FinQA dataset. Two Claude models wrote
briefs, each from five or six filing pages of one company. The rules were tuned on six companies.
The final test used six others, whose briefs were not used for tuning, and was scored once. The
targets were written down before scoring.

| | Result | 95% interval | Target | Met |
|---|---|---|---|---|
| Real wrong numbers that matter (both judges), marked proven | 0 of 10 | 0% to 28% | 0 | yes |
| Planted wrong numbers marked proven | 0 of 40 | 0% to 9% | at most 5% | not shown: the interval passes 5% |
| Correct numbers called wrong | 0 of 379 | 0% to 1% | at most 8% | yes |
| Correct numbers proven | 228 of 379 (60%) | 55% to 65% | at least 70% | **no** |
| Numbers in real briefs left to check by hand | 160 of 347 (46%) | 41% to 51% | at most 30% | **no** |

Numbers inside written-out calculations are left out of this table. Some correct numbers appear in
two versions of the same brief. On the briefs used for tuning, 73% of correct numbers were proven.

**Numbers that only one judge called wrong.** Two of these were marked proven:

- Final test: a credit facility "grew from $4.0 billion to a $5.0 billion ceiling". The first number is
  the commitment and the second is the ceiling, so nothing grew. $5.0 billion was marked proven, with a
  note that another number in the sentence is flagged. $4.0 billion was marked "looks wrong".
- Tuning briefs: "gross margin held at 27.5%", when it fell from 27.9%. It was marked proven, without a note.

If one judge is enough, about 1 in 16 wrong numbers that matter was marked proven in the final test.

## Compared with just asking

The same model was also asked, in one short request, to check the same briefs and list the wrong
numbers.

| Mistakes found | `veriquant check` | Plain request |
|---|---|---|
| Planted, final test | 28 of 30 | 28 of 30 |
| Planted, tuning briefs | 29 of 30 | 29 of 30 |
| Real mistakes that matter, all twelve companies | 8 of 8 | 7 of 8 |

"Found" means marked wrong or "looks wrong", and it was nearly always "looks wrong", which counts as
can't prove. In the final test, none of the 10 real wrong numbers and 3 of the 40 planted ones were
marked wrong. The other three planted mistakes were not marked proven:
two came out as can't prove without a warning, and one was listed as not checked because its amounts
were in words. For the tuning briefs, the answers were collected with a slightly earlier version of
the requests and run through the released code. Three of the eight real mistakes were in briefs used for tuning. A difference of one
mistake is not evidence that either way is better.

Planted mistakes are probably easier to find than real ones: in the same kind of plain request,
Haiku found 29 of the 30 planted in the tuning briefs but only 4 of the 8 real ones.

## Through the Claude Code plugin

After the final test, the six tuning briefs with planted mistakes were checked with the plugin itself:
a Claude Code session on Sonnet 5.6 that ran every step, about two and a half minutes per brief. The
questions were the same. The pass marks were written down first.

| | Result | Pass mark | Met |
|---|---|---|---|
| Planted mistakes flagged | 30 of 30 | at least 27 | yes |
| Planted mistakes with a number marked proven | 1 of 30 | 0 | **no** |
| Correct numbers called wrong | 0 of 68 | 0 | yes |
| Correct numbers proven | 47 of 68 (69%) | at least 65% | yes |

The one that missed its mark: "fell from $2,055 million to $1,250 million in 2015 alone, down 39.2%".
The first number and the percentage are wrong, and both were marked "looks wrong". $1,250 million is
right for the end of 2015. It was marked proven, with a note that another number in the sentence is flagged.

The rules were tuned on these briefs, so this shows that the plugin works and not how accurate it is
on new ones.

## Management reports, version 0.2.1

An AI agent that had not seen VeriQuant invented six companies, each with an Excel workbook and a
one-page report, and planted five mistakes in every report. Real plugin sessions on Sonnet 5.6 checked
them. The pass marks were written down first: at least 80% of the correct numbers proven for each
company, no planted mistake proven, no correct number called wrong.

| | First three | Next three | Met |
|---|---|---|---|
| Planted mistakes with the number marked proven | 0 of 15 | 0 of 15 | yes |
| Planted mistakes marked wrong or "looks wrong" | 15 of 15 | 14 of 15 | |
| Correct numbers called wrong | 0 of 88 | 0 of 79 | yes |
| Correct numbers proven | 46 of 88 (52%) | 34 of 79 (43%) | **no** |

The rules were changed after the first three, and frozen before the next three were checked. The first
three then reached 84 of 88, the next three only 43%. So the changes helped with reports like those
they were made for, and much less with new ones. A few more rules were added after the second three,
and have not been tested on new reports.

Most of the correct numbers that were left had the right value in the right cell, and code could not
confirm that the words fit: "the forecast we shared with you in June", or "GOP" for gross operating
profit. One invented author and one page each make this an easy sample, if anything.

### Three more in Word, version 0.2.2

The same agent invented three more companies (a quarry, a school and a charity), this time with Word
reports. The version was frozen before they were checked, and the pass marks stayed the same.

| | Result | Met |
|---|---|---|
| Planted mistakes with the number marked proven | 0 of 15 | yes |
| Planted mistakes marked wrong or "looks wrong" | 14 of 15 | |
| Correct numbers called wrong | 0 of 77 | yes |
| Correct numbers proven | 37 of 77 (48%): 15 of 29, 12 of 24 and 10 of 24 | **no** |

Of the 40 correct numbers left, 14 were under "number matches, wording not confirmed", and none of the
planted mistakes was. The other 26 have two causes. For 16, code found no unit that it could rely on.
For 10, it could not find the two figures behind a variance.

### Three more in Word, version 0.2.3

The rules were changed for the two causes above. Before that, another agent wrote three new reports without
seeing the code or the earlier results. They were opened only after the rules were frozen, and scored once.
Version 0.2.2 was then run on the same answers.

| | 0.2.2 | 0.2.3 | Target |
|---|---|---|---|
| Planted mistakes with the number marked proven | 0 of 15 | 0 of 15 | 0 |
| Planted mistakes marked wrong or "looks wrong" | 15 of 15 | 15 of 15 | |
| Correct numbers called wrong | 0 of 80 | 0 of 80 | 0 |
| Correct numbers proven | 57 of 80 (71%) | 60 of 80 (75%) | 80%, **missed** |

So most of the rise from 48% comes from easier reports, and not from the new rules. On the three reports that the rules
were written for, they raise it from 37 to 54 of 77.

The tests for the new rules also found two gaps in 0.2.2 that a careless answer could slip through: a figure from a
separate plan sheet passed as the actual one, and "$18.10k" matched a price of $18.10 per tonne. Both are closed.

## Checking again after an edit

`--again` keeps the earlier answer for a number that an edit cannot have affected. The danger is a number that the
edit made false and that still says "proven". An agent that had not seen the code edited six checked reports and their
workbooks, as someone does with a second draft. Each edit made at least one proven number false or unsupported.
After each round with a slip the rules were changed, and a new agent wrote new edits.

| Round | Edits | Still "proven" | What got through |
|---|---|---|---|
| 1 | 20 | 1 | "every comparison is with the same period last year", added in another paragraph |
| 2 | 25 | 2 | New figures in a row that the sentence names, while the answer cites another cell |
| 3 | 30 | 3 | The same for a reason or comparison in other words. The three numbers themselves were still right |
| 4, workbook edits only | 20 | **0** | |

Only round 4 was run on the final rules. No slips in 20 edits does not mean never. One gap is known: a reason
that rests on another table, in other words than its row.

"Not kept" means that the number is asked again, not that the new answer is right. The cost was measured on 24 harmless
edits, such as a typo or one corrected figure: 350 of 456 proven answers (77%) were kept.

## Careless answers

To test the code alone, 131 small cases were written, most with a wrong claim and an answer that calls
it supported. In 11 of them the check still ends with every number proven: 4 of those claims are true, 4 rest on
a unit or currency that the source does not state, and 3 are known gaps: basic earnings per share
called only "earnings per share" and a source that copies the memo, which both get a note, and a total
that leaves a part out.
