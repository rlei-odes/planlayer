"""Actuals (TD-07) as raw ERP rows: billing lines, GL lines and monthly FX rates.

Amounts are integer cents internally. GL lines are ledger-signed (debit positive): costs are
positive, revenue negative. Every series has its own random generator, seeded from the series
key, so changing one part of the data does not shift the rest.

Activity credits are booked as actual hours x rate on the credit accounts (TD-21). Cost
forwarding is booked last, from the month's balances (TD-22).

Patterns: growth, seasonality (August shutdown, Q4 sales peak, bonus months for personnel),
noise, one-off spikes, negative corrections, months netting to exactly zero (a posting and its
reversal) and months with no posting at all, kept distinct.
"""

import math
import random
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from gen_testdata.calendar import add_months
from gen_testdata.master import (
    ACTIVITY_TYPES,
    CUSTOMER_TRADES,
    FORWARDINGS,
    LEAD_DAYS,
    LEGAL_FORM,
    LINE_REVENUE_ACCOUNT,
    OPPORTUNITIES_PER_COUNTRY,
    OPPORTUNITY_LINES,
    OPPORTUNITY_MONTHS,
    OPPORTUNITY_STAGES,
    PROSPECT_SHARE,
    PROSPECT_STEMS,
    SEGMENTS,
    Account,
    CostCenter,
    Customer,
    Master,
    WorkCenter,
    business_line_of,
)

BASE_RATE_MICRO = {"EUR": 1_000_000, "CHF": 1_050_000, "PLN": 232_000, "USD": 920_000}

# Factor per calendar month (index 1..12).
SEASON = {
    "production": {8: 0.55, 12: 0.85},
    "sales": {1: 0.85, 8: 0.7, 10: 1.1, 11: 1.2, 12: 1.3},
    "admin": {},
}
BONUS_MONTHS = {6: 1.6, 12: 1.6}  # personnel: 13th salary and bonus

# Probabilities per series month, cumulative.
P_MISSING = 0.03
P_ZERO = 0.035
P_SPIKE = 0.04
P_CORRECTION = 0.043
P_SPLIT = 0.2


def fx_rate_micro(currency: str, period_index: int) -> int:
    """Rate local -> EUR in millionths, drifting smoothly per month."""
    if currency == "EUR":
        return 1_000_000
    return round(BASE_RATE_MICRO[currency] * (1 + 0.03 * math.sin(period_index / 4)))


def cents(value: int) -> str:
    sign = "-" if value < 0 else ""
    value = abs(value)
    return f"{sign}{value // 100}.{value % 100:02d}"


def _cents(text: str) -> int:
    """ "-12.34" -> -1234: the inverse of ``cents``."""
    negative = text.startswith("-")
    whole, frac = text.lstrip("-").split(".")
    value = int(whole) * 100 + int(frac)
    return -value if negative else value


def micro(value: int) -> str:
    return f"{value // 1_000_000}.{value % 1_000_000:06d}"


# A sales order: ordered, entity, country, customer, product, business line, quantity, local
# amount, currency, expected invoice date.
Order = tuple[date, str, str, str | None, str, str, int, str, str, date]


@dataclass
class Rows:
    """Row generators in the column order of the bronze tables."""

    master: Master
    seed: int

    def __post_init__(self) -> None:
        self.periods = self.master.calendar.periods
        self.currency = {e.code: e.currency for e in self.master.entities}
        self._doc: dict[str, int] = defaultdict(int)
        # Sales revenue to book in the GL: (entity, cost center, period, account) -> local cents.
        self._revenue: dict[tuple[str, str, date, str], int] = defaultdict(int)
        self._sales_done = False
        self._orders: list[Order] = []
        # The last twelve months' sales per country and business line, in EUR cents: what an
        # opportunity is sized by.
        self._year_sales: dict[tuple[str, str], float] = defaultdict(float)

    def capacity_hours(self) -> Iterator[tuple[object, ...]]:
        """(periode, arbpl, lstar, menge): actual hours per work center, activity type and
        month, with the production season (August shutdown) and noise."""
        for wc in self.master.work_centers:
            for activity, _rate, hours in wc.outputs:
                for period, value in self._hours(wc, activity, hours):
                    yield (period, wc.code, activity, value)

    def _hours(self, wc: WorkCenter, activity: str, hours: int) -> list[tuple[date, str]]:
        """A work center's actual hours of one activity type per month, as booked."""
        rng = random.Random(f"{self.seed}:hours:{wc.code}:{activity}")
        out = []
        for period in self.periods:
            factor = SEASON["production"].get(period.month, 1.0) * rng.uniform(0.9, 1.1)
            out.append((period, f"{hours * factor:.2f}"))
        return out

    def _credit_lines(self) -> Iterator[tuple[object, ...]]:
        """Activity credits (ADR 0013, TD-21): each month, a productive cost center is credited
        actual hours x rate per activity type on the type's account, one posting per work center,
        credit-side (negative) in the ledger."""
        credited = {code: account for code, _name, account in ACTIVITY_TYPES}
        entity = {cc.code: cc.entity for cc in self.master.cost_centers}
        for wc in self.master.work_centers:
            for activity, rate, hours in wc.outputs:
                for i, (period, value) in enumerate(self._hours(wc, activity, hours)):
                    eur_cents = round(float(value) * rate * 100)
                    local = self._to_local(eur_cents, entity[wc.cost_center], i)
                    yield (
                        self._doc_no(entity[wc.cost_center]),
                        1,
                        entity[wc.cost_center],
                        date(period.year, period.month, 28),
                        wc.cost_center,
                        credited[activity],
                        cents(-local),
                        self.currency[entity[wc.cost_center]],
                    )

    def fx_rates(self) -> Iterator[tuple[object, ...]]:
        for i, period in enumerate(self.periods):
            for currency in sorted(set(self.currency.values())):
                yield (period, currency, micro(fx_rate_micro(currency, i)))

    def _to_local(self, eur_cents: float, entity: str, period_index: int) -> int:
        rate = fx_rate_micro(self.currency[entity], period_index)
        return round(eur_cents * 1_000_000 / rate)

    def _doc_no(self, entity: str) -> str:
        self._doc[entity] += 1
        return f"{entity}{self._doc[entity]:09d}"

    def billing_lines(self) -> Iterator[tuple[object, ...]]:
        """(vbeln, posnr, fkdat, bukrs, land1, matnr, fkimg, netwr_lc, waers, kunnr, auart)

        Each invoice also has its sales order, placed a lead time before it; orders placed by
        the anchor for invoices after it come from the months that follow, which are drawn on
        but not billed. Customers, business lines and orders have random streams of their own,
        so the billed quantities and amounts stay as they were without them."""
        countries = {c.code: c for c in self.master.countries}
        sales_cc = {c.code: self._sales_cc(c.sales_cc).code for c in self.master.countries}
        buyers: dict[str, list[Customer]] = defaultdict(list)
        for k in self.master.customers:
            buyers[k.country].append(k)
        anchor = self.master.calendar.anchor
        later = [add_months(self.periods[-1], m) for m in range(1, 13)]
        for product in self.master.products:
            business_line = business_line_of(product.group, product.line)
            low, high = LEAD_DAYS[business_line]
            for country_code in product.countries:
                country = countries[country_code]
                entity = country.entity
                rng = random.Random(f"{self.seed}:sales:{product.code}:{country_code}")
                pick = random.Random(f"{self.seed}:buyer:{product.code}:{country_code}")
                lead = random.Random(f"{self.seed}:order:{product.code}:{country_code}")
                choices = buyers[country_code]
                weights = [k.weight for k in choices]
                base = product.monthly_qty * rng.uniform(0.5, 1.5)
                discount = rng.uniform(0.88, 1.0)
                for i, period in enumerate([*self.periods, *later]):
                    billed = i < len(self.periods)
                    factor = SEASON["sales"].get(period.month, 1.0) * 1.03 ** (i / 12)
                    qty = round(base * factor * rng.uniform(0.75, 1.25))
                    r = rng.random()
                    lines: list[int] = []
                    if r < 0.003:
                        lines = [-rng.randint(1, 2)]  # return
                    elif r < 0.006:
                        lines = [max(qty, 1), -max(qty, 1)]  # invoice and its credit note
                    elif qty > 0:
                        lines = [qty]
                    customer = pick.choices(choices, weights)[0].code if choices else None
                    for q in lines:
                        eur = q * product.price_eur_cents * discount
                        local = self._to_local(eur, entity, i)
                        day = date(period.year, period.month, rng.randint(1, 28))
                        if q > 0 and len(lines) == 1:
                            ordered = day - timedelta(days=lead.randint(low, high))
                            if self.periods[0] <= ordered <= anchor:
                                self._orders.append(
                                    (ordered, entity, country_code, customer, product.code,
                                     business_line, q, cents(local), self.currency[entity], day)
                                )  # fmt: skip
                        if not billed:
                            continue
                        if i >= len(self.periods) - 12:
                            self._year_sales[(country_code, business_line)] += eur
                        account = LINE_REVENUE_ACCOUNT[product.line]
                        self._revenue[(entity, sales_cc[country_code], period, account)] -= local
                        doc = self._doc_no(entity)
                        yield (
                            doc,
                            1,
                            day,
                            entity,
                            country_code,
                            product.code,
                            q,
                            cents(local),
                            self.currency[entity],
                            customer,
                            business_line,
                        )
        self._sales_done = True

    def order_lines(self) -> Iterator[tuple[object, ...]]:
        """(vbeln, posnr, audat, bukrs, land1, kunnr, matnr, auart, kwmeng, netwr_lc, waers,
        fkdat_plan): the sales orders behind the invoices. Needs billing first."""
        if not self._sales_done:
            raise RuntimeError("billing_lines() must be consumed before order_lines()")
        number: dict[str, int] = defaultdict(int)
        for order in sorted(self._orders, key=lambda o: (o[0], o[1], o[4])):
            entity = order[1]
            number[entity] += 1
            yield (f"A{entity}{number[entity]:08d}", 1, *order)

    def opportunities(self) -> Iterator[tuple[object, ...]]:
        """(opp_id, opp_name, bukrs, land1, kunnr, prospect_name, auart, matnr, stage,
        probability, close_date, delivery_date, amount_lc, waers): the CRM's open deals at the
        anchor, each a few percent of its country's yearly sales in its business line. A prospect
        has a name and no customer number; a deal without a delivery date hasn't been scheduled.
        Needs billing first."""
        if not self._sales_done:
            raise RuntimeError("billing_lines() must be consumed before opportunities()")
        anchor = self.master.calendar.anchor
        rate_index = len(self.periods) - 1  # the anchor month's rate
        buyers: dict[str, list[Customer]] = defaultdict(list)
        for k in self.master.customers:
            buyers[k.country].append(k)
        number = 0
        for country in self.master.countries:
            rng = random.Random(f"{self.seed}:opportunities:{country.code}")
            offered = [
                p
                for p in self.master.products
                if country.code in p.countries
                and business_line_of(p.group, p.line) in OPPORTUNITY_LINES
            ]
            choices = buyers[country.code]
            if not offered or not choices:
                continue
            lines = list(OPPORTUNITY_LINES)
            for _ in range(rng.randint(*OPPORTUNITIES_PER_COUNTRY)):
                number += 1
                line = rng.choices(lines, [OPPORTUNITY_LINES[b] for b in lines])[0]
                product = rng.choice(
                    [p for p in offered if business_line_of(p.group, p.line) == line] or offered
                )
                line = business_line_of(product.group, product.line)
                months_ahead = rng.randint(1, OPPORTUNITY_MONTHS)
                # Deals closing soon are further along.
                top = len(OPPORTUNITY_STAGES) - 1 - (months_ahead - 1) * 3 // OPPORTUNITY_MONTHS
                stage, probability = OPPORTUNITY_STAGES[rng.randint(0, top)]
                month = add_months(date(anchor.year, anchor.month, 1), months_ahead)
                closes = date(month.year, month.month, rng.randint(1, 28))
                low, high = LEAD_DAYS[line]
                delivers = (
                    closes + timedelta(days=rng.randint(low, high)) if rng.random() < 0.8 else None
                )
                if rng.random() < PROSPECT_SHARE:
                    customer = None
                    segment = rng.choice(SEGMENTS)
                    stem = rng.choice(PROSPECT_STEMS)
                    buyer = f"{stem} {CUSTOMER_TRADES[segment]} {LEGAL_FORM[country.code]}"
                    prospect: str | None = buyer
                else:
                    k = rng.choices(choices, [c.weight for c in choices])[0]
                    customer, buyer, prospect = k.code, k.name, None
                eur = self._year_sales[(country.code, line)] * rng.uniform(0.02, 0.1)
                local = round(self._to_local(eur, country.entity, rate_index), -2)
                yield (
                    f"OPP-{number:05d}",
                    f"{product.name} for {buyer}",
                    country.entity,
                    country.code,
                    customer,
                    prospect,
                    line,
                    product.code,
                    stage,
                    probability,
                    closes,
                    delivers,
                    cents(int(local)),
                    self.currency[country.entity],
                )

    def gl_lines(self) -> Iterator[tuple[object, ...]]:
        """(belnr, buzei, bukrs, budat, kostl, saknr, betrag_lc, waers). Needs billing first."""
        if not self._sales_done:
            raise RuntimeError("billing_lines() must be consumed before gl_lines()")
        for (entity, cc_code, period, account_code), local in sorted(self._revenue.items()):
            day = date(period.year, period.month, 28)
            yield (
                self._doc_no(entity),
                1,
                entity,
                day,
                cc_code,
                account_code,
                cents(local),
                self.currency[entity],
            )
        # Each cost center's ledger balance per month, in local cents, for full forwarding.
        balance: dict[tuple[str, date], int] = defaultdict(int)

        def counted(lines: Iterator[tuple[object, ...]]) -> Iterator[tuple[object, ...]]:
            for line in lines:
                day = line[3]
                assert isinstance(day, date)
                balance[(str(line[4]), date(day.year, day.month, 1))] += _cents(str(line[6]))
                yield line

        for cc in self.master.cost_centers:
            for account in self.master.accounts:
                yield from counted(self._cost_series(cc, account))
        yield from counted(self._credit_lines())
        yield from self._forwarding_lines(balance)

    def _forwarding_lines(
        self, balance: dict[tuple[str, date], int]
    ) -> Iterator[tuple[object, ...]]:
        """Cost forwarding (ADR 0018, TD-22): per forwarding and month one document, the
        receivers charged (debit) and the source credited (credit) with their sum, so the
        document balances. Receivers outside the variant or their validity get nothing."""
        by_name = {cc.name: cc for cc in self.master.cost_centers}
        for f in FORWARDINGS:
            source = by_name.get(f.source)
            if source is None:
                continue
            for i, period in enumerate(self.periods):
                if not source.valid_from <= period <= source.valid_to:
                    continue
                receivers = [
                    (by_name[name], q)
                    for name, q in f.receivers
                    if name in by_name
                    and by_name[name].entity == source.entity
                    and by_name[name].valid_from <= period <= by_name[name].valid_to
                ]
                if f.method == "full":
                    left = balance[(source.code, period)]
                    charges = [round(left * q / 100) for _, q in receivers] if left > 0 else []
                else:
                    charges = [
                        self._to_local(q * f.rate * 100 / 12, source.entity, i)
                        for _, q in receivers
                    ]
                if not any(charges):
                    continue
                doc = self._doc_no(source.entity)
                day = date(period.year, period.month, 28)
                lines = [(cc.code, c) for (cc, _), c in zip(receivers, charges, strict=True)]
                lines.append((source.code, -sum(charges)))
                for n, (cc_code, amount) in enumerate(lines, start=1):
                    balance[(cc_code, period)] += amount
                    yield (
                        doc,
                        n,
                        source.entity,
                        day,
                        cc_code,
                        f.account,
                        cents(amount),
                        self.currency[source.entity],
                    )

    def _cost_series(self, cc: CostCenter, account: Account) -> Iterator[tuple[object, ...]]:
        if cc.function not in account.functions:
            return
        rng = random.Random(f"{self.seed}:gl:{cc.code}:{account.code}")
        if rng.random() > self.master.variant.account_share:
            return  # not every cost center uses every eligible account
        base = account.monthly_eur * 100 * rng.lognormvariate(0, 0.5)
        flat = account.group == "DEPRECIATION"
        for i, period in enumerate(self.periods):
            if not cc.valid_from <= period <= cc.valid_to:
                continue
            factor = 1.04 ** (i / 12)
            if not flat:
                factor *= SEASON[cc.function].get(period.month, 1.0) * rng.uniform(0.92, 1.08)
                if account.group == "PERSONNEL":
                    factor *= BONUS_MONTHS.get(period.month, 1.0)
            r = rng.random()
            if r < P_MISSING:
                continue
            # Ledger signs: revenue accounts are credited (negative), cost accounts debited.
            eur = base * factor * (-1 if account.account_type == "revenue" else 1)
            amounts: list[float]
            if r < P_ZERO:
                amounts = [eur, -eur]
            elif r < P_SPIKE:
                amounts = [eur * 3]
            elif r < P_CORRECTION:
                amounts = [-eur * 0.3]
            elif rng.random() < P_SPLIT:
                amounts = [eur * 0.6, eur * 0.4]
            else:
                amounts = [eur]
            locals_ = [self._to_local(a, cc.entity, i) for a in amounts]
            if r < P_ZERO:
                locals_[1] = -locals_[0]  # exact reversal, so the month nets to 0.00
            doc = self._doc_no(cc.entity)
            day = date(period.year, period.month, rng.randint(1, 28))
            for line, local in enumerate(locals_, start=1):
                yield (
                    doc,
                    line,
                    cc.entity,
                    day,
                    cc.code,
                    account.code,
                    cents(local),
                    self.currency[cc.entity],
                )

    def _sales_cc(self, name: str) -> CostCenter:
        return next(
            cc
            for cc in self.master.cost_centers
            if cc.name == name or cc.name.startswith(name + " ")
        )
