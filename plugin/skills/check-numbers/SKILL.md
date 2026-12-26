---
name: check-numbers
description: Check every number in a report, memo or summary against the Excel workbooks, CSV tables and text files it came from, with the VeriQuant command. Use when the user asks to check, verify or prove the numbers in a document.
allowed-tools: Bash(veriquant check --prepare *) Bash(veriquant check --finish *) PowerShell(veriquant check --prepare *) PowerShell(veriquant check --finish *)
---

# Check the numbers in a report

VeriQuant writes questions about each number, a fresh agent answers them, and VeriQuant's code
checks the answers. You run the steps and pass on the result. You do not answer the questions
yourself, because you may have written the report.

1. **Find the files.** You need the report (`.docx`, `.md` or `.txt`) and the files its numbers came from
   (`.xlsx`, `.xlsm`, `.csv`, `.txt` or `.md`). If the sources are not clear, ask the user. Never write a source file
   yourself from memory or from the report: that would prove your own mistakes. If a source is a
   PDF or Word file, ask the user for a text copy of it. Do not convert the report yourself. If only one sheet of a workbook belongs to
   the report, name it as `accounts.xlsx#Income`.

2. **Write the questions** into a new folder in the current directory. Keep `--prepare` first:

   ```
   veriquant check --prepare veriquant-check-1 report.md --source accounts.xlsx --source notes.txt
   ```

   Run this and the command in step 4 on their own, not joined with other commands. If that folder
   exists, use the next number. Nothing is sent by this command.
   If the command is not found or does not know `--prepare`, ask the user before you run
   `pip install --upgrade git+https://github.com/anshulkaithakkal/veri-quant`.

3. **Start the agent `veriquant:number-reader`** with only this prompt, and the full path of the
   folder filled in: `Answer the requests in FOLDER/questions.md`. Do not tell it what
   you expect or what the report is about. Wait until it is done.

4. **Check the answers:**

   ```
   veriquant check --finish veriquant-check-1
   ```

   It prints the report and saves it as `report.txt` in that folder. For a Word report it also saves a
   copy with comments, named like `report-checked.docx`. If the output is cut off, read
   that file. Do not redirect the output yourself.

   Exit code 0 means every number is proven, 3 that some are not, and 4 that at least one is wrong.
   All three are finished checks. Exit code 1 means the check did not finish, so nothing is
   verified. If it says that a reply is missing or not valid JSON, start a new agent once for that
   request. Never write or edit a reply yourself.

5. **Report the result.** Show the user the summary. Call a number verified only if its status is
   proven. List every wrong number, every one that looks wrong and every one that can't be proven,
   with its reason. For those under "number matches, wording not confirmed", say how many there are and that
   the user should compare the words with the cell. If there is a commented Word copy, give its path.
   Numbers under "not checked" were not checked. If a unit was assumed, name it and ask the user to
   confirm it. Do not soften or overrule a result.

   You may add what you found when you compared a flagged number with the source yourself, such as
   the figure it should be. Put it under a heading of its own that says it is your reading and not
   VeriQuant's result. Never call a number verified because you looked at it.

6. **Do not change the report** unless the user asks. After any edit, the check no longer covers it:
   run it again with a new folder. Tell the user that the folder holds a copy of the report and its
   sources, and can be deleted.
