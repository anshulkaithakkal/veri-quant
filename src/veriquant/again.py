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
from veriquant.library import ADDRESS, AnySource, Library, TextSource
from veriquant.memo import contexts, read_memo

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
    if [_shape(source) for source in old_library.sources] != [
        _shape(source) for source in library.sources
    ]:
        return {}  # with another row, column or title, another figure may fit better
    before, now = contexts(read_memo(old_memo)), contexts(read_memo(memo))
    same_sources = [s.sha256 for s in old_library.sources] == [s.sha256 for s in library.sources]
    proven = {
        result.number.id
        for result in judge(old_memo, old_library, answers).results
        if result.status is Finding.PROVEN
    }
    kept = {}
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
            if _same_figures(answer, old_library, library):
                kept[new] = answer
    return kept


def _by_context(contexts: dict[int, Hashable]) -> dict[Hashable, list[int]]:
    found: dict[Hashable, list[int]] = {}
    for number, context in contexts.items():
        found.setdefault(context, []).append(number)
    return found


def _shape(source: AnySource) -> Hashable:
    """Everything about a source except its figures."""
    if isinstance(source, TextSource):
        return source.name, tuple(without_figures(line) for line in source.lines)
    rows = tuple((row.name, row.section, row.account, row.note) for row in source.rows)
    return source.name, source.title, source.headings, rows, source.default_scale


def without_figures(text: str) -> str:
    return re.sub(r"\d[\d,.]*", "#", text)


def _same_figures(answer: Answer, old: Library, new: Library) -> bool:
    cited = {address for address, _ in answer.evidence} | set(ADDRESS.findall(answer.calculation))
    for address in cited:
        before, now = old.row_of(address), new.row_of(address)
        if before is None or now is None:
            if before != now:
                return False
            continue
        (source, line), (other, _) = before, now
        if isinstance(source, TextSource) and isinstance(other, TextSource):
            # A sentence often leans on the ones around it.
            around = slice(max(0, line - 2), line + 1)
            if source.lines[around] != other.lines[around]:
                return False
            continue
        place = old.find(address)
        if place != new.find(address) or (place is None and source.sha256 != other.sha256):
            return False
    return True
