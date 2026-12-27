"""The database's own refusals in the reader's language (ADR 0045). The triggers of released
migrations raise them in English; the known ones are listed here, their values as placeholders.
One that isn't listed shows as the database said it."""

import re
from functools import cache

from planlayer.texts import Text, mark, tr
from planlayer.words import ROUND_STATUS, STATUS

LOCKED = "plan values are locked: "  # how the lock triggers begin

KNOWN = (
    # Plan values: why a cell is locked.
    mark("the cost center is {status}"),
    mark("the entity's sales are {status}"),
    mark("the planning round is {round_status}"),
    mark("the account is not in the cost center's account set"),
    mark("the account is not in the module's accounts"),
    mark("the account is not planned in the round"),
    mark("the account is written by cost forwarding"),
    mark("the account is written by personnel costs"),
    mark("the cost center is not enabled in the round"),
    mark("the cost center is not planned in the round"),
    mark("the cost center is not productive in the round"),
    mark("the entity is not enabled in the round"),
    mark("the round doesn't plan sales"),
    mark("the round has no workforce planning"),
    mark("the version has no planning round"),
    mark("the month is closed in this forecast"),
    # Forwarding, personnel costs and positions.
    mark("only controllers change cost forwarding"),
    mark("HR hasn't handed this cost center's pay over yet"),
    mark("HR releases access control first"),
    mark("the controller opens the round first"),
    mark("only HR and controllers change the personnel cost rules"),
    mark("only HR changes HR's salary"),
    mark("only HR changes who reads pay"),
    mark("only HR charges a position to another cost center"),
    mark("only HR confirms pay"),
    mark("only HR does this"),
    mark("only HR excludes a position from a rule"),
    mark("only controllers remove a position taken from HR"),
    mark("a position taken from HR keeps its number, name and entry date"),
    # Item lists.
    mark("a controller takes over a list only from a disabled owner, for themself or someone who "
         "plans its cost center"),
    mark("a list moves only to a cost center you plan"),
    mark("only the list's owner changes its visibility"),
    mark("only the list's owner moves it"),
    # Investments.
    mark("a declined investment is not taken over"),
    mark("a kept investment cannot be pointed at another item"),
    mark("a kept investment is one of the round's on the same cost center"),
    mark("a kept investment is one of the round's"),
    mark("a large project's cash out is its lines'"),
    mark("a large project's line is taken over with its project"),
    mark("an investment can only be part of a large project"),
    mark("an investment take-over decision cannot be changed"),
    mark("cash out of {total} is more than the investment's amount"),
    mark("investments are changed by those who plan the cost center"),
    mark("investments are taken over from the year before"),
    mark("only an approver above the cost center or a controller confirms investments"),
    # Goals.
    mark("a cost center's goal contributes to an entity goal, nothing else"),
    mark("a goal belongs to a cost center"),
    mark("a goal contributes to entity goals of its own entity and year"),
    mark("a goal is taken over into the next fiscal year of the same unit"),
    mark("a goal is taken over into the next fiscal year"),
    mark("a goal keeps its fiscal year and its entity or cost center"),
    mark("a goal take-over decision cannot be changed"),
    mark("a kept goal cannot be pointed at another goal"),
    mark("a large project's line serves its project's goal"),
    mark("an entity goal belongs to an entity"),
    mark("an investment serves a goal of its cost center or its entity"),
    mark("an investment serves a goal of its round's fiscal year"),
    mark("an operative goal contributes to nothing"),
    mark("goals of years outside {first} to {last} contribute to the initiative"),
    mark("the goal is {goal_status}; nothing to take over"),
    mark("the initiative {code} doesn't run in {year}"),
    mark("the initiative {code} is closed"),
)  # fmt: skip

GOAL_STATUS = {
    "achieved": mark("achieved"),
    "missed": mark("missed"),
    "dropped": mark("dropped"),
}
_WORDS = {"status": STATUS, "round_status": ROUND_STATUS, "goal_status": GOAL_STATUS}


@cache
def _patterns() -> tuple[tuple[str, re.Pattern[str]], ...]:
    return tuple(
        (template, re.compile(re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", re.escape(template))))
        for template in KNOWN
    )


def from_database(error: BaseException | None) -> Text:
    """What a trigger refused, from the first line of its error."""
    first = (str(error).splitlines() or [""])[0].removeprefix(LOCKED)
    for template, pattern in _patterns():
        if found := pattern.fullmatch(first):
            values = found.groupdict()
            words = {k: _WORDS[k] for k in values if k in _WORDS}
            if all(values[k] in known for k, known in words.items()):
                shown = {k: tr(words[k][v]) if k in words else v for k, v in values.items()}
                return tr(template, **shown)
    return Text(first, first)
