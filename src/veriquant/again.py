"""Which answers from an earlier check still hold after the memo or a source was edited.

An answer says where a number comes from and that the words fit. It is kept only if everything it
was based on is the same: the words around the number, and the cells it points to. Code judges
every kept answer again, with the files as they are now, so a kept answer saves a question and
proves nothing by itself.
"""

import re
from collections.abc import Hashable

from veriquant.check import Answer, Answers, judge
from veriquant.claims import Finding
from veriquant.library import ADDRESS, AnySource, Library, TextSource, plain
from veriquant.match import terms
from veriquant.memo import Context, contexts, read_memo
from veriquant.source import Row

# A figure anywhere in the sources can break a record or a streak, so no cell settles these.
_RANKED = re.compile(
    r"\b(?:highest|lowest|largest|smallest|biggest|best|worst|strongest|weakest|most|least|fastest"
    r"|slowest|record|peak|first|second|third|fourth|fifth|only|top|consecutive|in a row|straight"
    r"|running|every|each|always|never|since)\b",
    re.I,
)


def still_valid(
    old_memo: str, old_library: Library, answers: Answers, memo: str, library: Library
) -> dict[int, Answer]:
    """The earlier answers that can stay, by the id that their number has now."""
    before, now = contexts(read_memo(old_memo)), contexts(read_memo(memo))
    pairs = list(zip(old_library.sources, library.sources, strict=False))
    if len(old_library.sources) != len(library.sources) or any(
        type(old) is not type(new)
        or old.name != new.name
        or (isinstance(old, TextSource) and _shape(old) != _shape(new))
        for old, new in pairs
    ):
        return {}  # the addresses may mean something else, or a text says something else
    reshaped = {new.name for old, new in pairs if _shape(old) != _shape(new)}
    # A new row or title in one table may fit a number that was found in another.
    added = [_labels(new) - _labels(old) for old, new in pairs]
    new_words = _words(" ".join(label for labels in added for label in labels))
    same_sources = [s.sha256 for s in old_library.sources] == [s.sha256 for s in library.sources]
    moved = _changed_rows(old_library, library)
    proven = {
        result.number.id
        for result in judge(old_memo, old_library, answers).results
        if result.status is Finding.PROVEN
    }
    named = [_words(name) for name in moved] + _changed_lines(old_library, library)
    changed = {new.name for old, new in pairs if _raw(old) != _raw(new)}
    kept, reopened = {}, set()
    old_ids, new_ids = _by_context(before), _by_context(now)
    for context, ids in new_ids.items():
        earlier = old_ids.get(context, [])
        if len(earlier) != len(ids):
            continue  # the same words more or fewer times: which is which is unclear
        for old, new in zip(earlier, ids, strict=True):
            answer = answers.by_id.get(old)
            if not isinstance(answer, Answer) or _RANKED.search(now[new].sentence):
                continue
            # What was not proven may be right with the new figures, wherever they are.
            if not same_sources and old not in proven:
                continue
            said = _words(" ".join((now[new].sentence, *now[new].labels)))
            if new_words & (said | _words(" ".join(now[new].headings))):
                continue
            if (
                any(name and name <= said for name in named)
                or _says_more(answer, said, library, changed)
                or not _same_figures(answer, old_library, library, reshaped, moved)
            ):
                reopened.add(_place(now[new]))
                continue
            kept[new] = answer
    # "Wages were 14.7k over and took 38.6% of sales": new wages change both.
    return {new: answer for new, answer in kept.items() if _place(now[new]) not in reopened}


# Words that add no claim to a figure and the names of its cells.
_PLAIN = frozenset(
    {"stand", "stood", "come", "came", "amount", "amounted", "total", "reach", "reached", "hold"}
    | {"held", "end", "ended", "month", "year", "quarter", "period", "date", "there", "had"}
)


def _says_more(answer: Answer, said: frozenset[str], library: Library, changed: set[str]) -> bool:
    """Whether the sentence claims more than its cells say, when a table it uses has new figures.

    A reason or a comparison ("helped by lower ingredient costs", "the furthest ahead") can rest
    on any row, and can name it in any words. One that rests on another table is not noticed,
    unless the sentence names the row.
    """
    names, uses_changed = [], False
    for address in _cited(answer):
        found = library.row_of(address)
        if found is None:
            return True
        source, line = found
        uses_changed |= source.name in changed
        if isinstance(source, TextSource):
            names.append(source.lines[line - 1])
        elif 1 <= line <= len(source.rows):
            row = source.rows[line - 1]
            names += [source.title, *source.headings, row.name, row.section, row.account]
    return uses_changed and not said <= _words(" ".join(names)) | _PLAIN


def _cited(answer: Answer) -> set[str]:
    return {address for address, _ in answer.evidence} | set(ADDRESS.findall(answer.calculation))


def _raw(source: AnySource) -> Hashable:
    if isinstance(source, TextSource):
        return tuple(source.lines)
    return tuple(tuple(cell.raw for cell in row.cells) for row in source.rows)


def _place(context: Context) -> Hashable:
    return context.headings, context.beside, context.sentence


def _words(text: str) -> frozenset[str]:
    """As `terms`, but "legacies" and "legacy" are one word."""
    return frozenset(re.sub(r"ie$", "y", word) for word in terms(text))


def _by_context(contexts: dict[int, Hashable]) -> dict[Hashable, list[int]]:
    found: dict[Hashable, list[int]] = {}
    for number, context in contexts.items():
        found.setdefault(context, []).append(number)
    return found


def _shape(source: AnySource) -> Hashable:
    """Everything about a source except its figures."""
    if isinstance(source, TextSource):
        return tuple(re.sub(r"\d[\d,.]*", "#", line) for line in source.lines)
    rows = tuple((row.name, row.section, row.account, row.note) for row in source.rows)
    return source.title, source.headings, rows, source.below, source.default_scale


def _labels(source: AnySource) -> set[str]:
    if isinstance(source, TextSource):
        return set()
    rows = {label for row in source.rows for label in (row.name, row.section, row.account)}
    return {source.title, *source.headings, *source.below, *rows}


def _changed_rows(old: Library, new: Library) -> set[str]:
    """The names of rows with another figure than before, in any table.

    "Income of 4.50m is slightly ahead" rests on the budget too, whichever cell the answer names,
    and the budget may be on another sheet.
    """

    def rows(library: Library) -> dict[str, list[Hashable]]:
        found: dict[str, list[Hashable]] = {}
        for source in library.sources:
            for row in () if isinstance(source, TextSource) else source.rows:
                raw = tuple(cell.raw for cell in row.cells)
                found.setdefault(_name(row), []).append((source.name, raw))
        return found

    before, now = rows(old), rows(new)
    return {name for name in before.keys() | now.keys() if before.get(name) != now.get(name)}


def _changed_lines(old: Library, new: Library) -> list[frozenset[str]]:
    """Each word of the text lines with another figure. A memo rarely repeats a whole line."""
    return [
        frozenset({word})
        for before, now in zip(old.sources, new.sources, strict=True)
        if isinstance(before, TextSource) and isinstance(now, TextSource)
        for line, other in zip(before.lines, now.lines, strict=True)
        if line != other
        for word in _words(other)
    ]


def _name(row: Row) -> str:
    return plain(row.account or row.name)


def _same_figures(
    answer: Answer, old: Library, new: Library, reshaped: set[str], changed_rows: set[str]
) -> bool:
    for address in _cited(answer):
        before, now = old.row_of(address), new.row_of(address)
        if before is None or now is None:
            return False
        (source, line), (other, _) = before, now
        if isinstance(source, TextSource) and isinstance(other, TextSource):
            # A sentence often leans on the ones around it.
            around = slice(max(0, line - 2), line + 1)
            if source.lines[around] != other.lines[around]:
                return False
            continue
        if source.name in reshaped or isinstance(source, TextSource):
            return False
        if not 1 <= line <= len(source.rows) or _name(source.rows[line - 1]) in changed_rows:
            return False
    return True
