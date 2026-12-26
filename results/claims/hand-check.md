# Check of 50 claims

**AI-labeled, not yet checked by a person.** Two AI judges each read the same 50 claims from the
[test set](baseline.md) with their reports, and called each one true, false or unclear.

| Label in the test set | Claims | Both say true | Both say false | Both say unclear | Split |
|---|---|---|---|---|---|
| True (FinQA's answer) | 25 | 22 | 1 | 2 | 0 |
| False (one number swapped) | 25 | 0 | 24 | 0 | 1 |

The judges agree with each other on 49 of 50 claims, and both agree with the label on 46.

The four other claims:

- `53812b260c54`, labeled true, both say false: the calculation multiplies an amount in dollars
  by a share price.
- `5a675f740917`, labeled true, both say unclear: the question asks about operating expenses, the
  report gives only pension expense.
- `c71fd909bee4`, labeled true, both say unclear: revenue can only be worked out from a rounded
  percentage.
- `726fa1a3b9db`, labeled false, one says false and one unclear: the question names no period, and
  the claim is the change over two years.

So swapping a number does make a claim false, with one arguable case. The labels taken from FinQA
are less reliable: 3 of 25 do not hold up. Two judges that are both AI models can share a mistake,
so their agreement is not proof.
