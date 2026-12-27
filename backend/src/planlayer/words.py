"""Words that sentences and exports take from a stored value: a status, a figure, a month. Each is
marked for translation here and shown with ``tr(STATUS[value])`` (``planlayer.texts``)."""

from datetime import date

from planlayer.texts import Text, mark, tr

# A cost center's or an entity's status in a round, as in "the cost center is submitted".
STATUS = {
    # Translators: a status inside a sentence, lower case: "the cost center is not started"
    "not_started": mark("not started"),
    # Translators: a status inside a sentence, lower case
    "in_progress": mark("in progress"),
    # Translators: a status inside a sentence, lower case: "the cost center is submitted"
    "submitted": mark("submitted"),
    # Translators: a status inside a sentence, lower case: "the cost center is approved"
    "approved": mark("approved"),
}
# A planning round's status, as in "the planning round is closed".
ROUND_STATUS = {
    # Translators: the status of a planning round inside a sentence, lower case
    "setup": mark("in setup"),
    # Translators: the status of a planning round inside a sentence, lower case
    "open": mark("open"),
    # Translators: the status of a planning round inside a sentence, lower case
    "closed": mark("closed"),
}
FIGURE = {"sales": mark("sales"), "order_intake": mark("order intake")}
# What a sales line is made of.
SALES_DIMENSION = {
    "business_line": mark("business line"),
    "customer": mark("customer"),
    "product": mark("product"),
    "country": mark("country"),
}
MONTHS = (
    mark("January"), mark("February"), mark("March"), mark("April"), mark("May"), mark("June"),
    mark("July"), mark("August"), mark("September"), mark("October"), mark("November"),
    mark("December"),
)  # fmt: skip
# Abbreviated month names, for column titles.
MONTHS_SHORT = (
    mark("Jan"), mark("Feb"), mark("Mar"), mark("Apr"), mark("May"), mark("Jun"),
    mark("Jul"), mark("Aug"), mark("Sep"), mark("Oct"), mark("Nov"), mark("Dec"),
)  # fmt: skip


def month_name(period: date) -> Text:
    return tr(MONTHS_SHORT[period.month - 1])


def month_year(period: date, *, short: bool = False) -> Text:
    """ "June 2026", or "Jun 2026"."""
    names = MONTHS_SHORT if short else MONTHS
    return tr("{month} {year}", month=tr(names[period.month - 1]), year=period.year)


def long_date(day: date) -> Text:
    """ "5 June 2026"."""
    return tr("{day} {month} {year}", day=day.day, month=tr(MONTHS[day.month - 1]), year=day.year)
