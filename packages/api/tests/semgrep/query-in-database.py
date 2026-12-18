"""Cases for the filter-in-the-database Semgrep rule (src/ai_app_platform/semgrep/query-in-database.yml).

Not a pytest module. The platform's pull request checks run it with
`semgrep --test --config src/ai_app_platform/semgrep/query-in-database.yml tests/semgrep/query-in-database.py`.
"""

from typing import Any

from ai_app_platform.paging import split_page

db: Any = None
q: Any = None


def flagged() -> None:
    # ruleid: filter-in-the-database
    active = [row for row in db.scalars(q) if row.is_active]

    # ruleid: filter-in-the-database
    count = len(db.scalars(q).all())

    # ruleid: filter-in-the-database
    first = db.scalars(q).all()[0]

    rows = list(db.scalars(q))
    # ruleid: filter-in-the-database
    current = [r for r in rows if r.is_active]

    results = db.execute(q).all()
    # ruleid: filter-in-the-database
    total = len(results)

    every = list(db.scalars(q).all())
    # ruleid: filter-in-the-database
    has_more = len(every) > 50
    # ruleid: filter-in-the-database
    last = every[49]

    found = list(db.execute(q))
    # ruleid: filter-in-the-database
    matching = [r for r in found if r.is_active]

    pairs = list(db.execute(q).all())
    # ruleid: filter-in-the-database
    pair_count = len(pairs)

    # ruleid: filter-in-the-database
    all_count = len(list(db.scalars(q).all()))

    # ruleid: filter-in-the-database
    second = list(db.scalars(q).all())[1]

    joined = list(db.scalars(q).unique().all())
    # ruleid: filter-in-the-database
    joined_more = len(joined) > 50

    joined_rows = db.scalars(q).unique().all()
    # ruleid: filter-in-the-database
    joined_active = [r for r in joined_rows if r.is_active]

    # ruleid: filter-in-the-database
    joined_count = len(db.scalars(q).unique().all())

    # ruleid: filter-in-the-database
    joined_list_count = len(list(db.scalars(q).unique().all()))

    # ruleid: filter-in-the-database
    joined_first = db.scalars(q).unique().all()[0]

    # ruleid: filter-in-the-database
    joined_list_first = list(db.scalars(q).unique().all())[0]

    print(
        active,
        count,
        first,
        current,
        total,
        has_more,
        last,
        matching,
        pair_count,
        all_count,
        second,
        joined_more,
        joined_active,
    )
    print(joined_count, joined_list_count, joined_first, joined_list_first)


def allowed() -> None:
    # ok: filter-in-the-database
    active = list(db.scalars(q.where(True)))

    # ok: filter-in-the-database
    by_code = {row.code: row for row in db.scalars(q)}

    # ok: filter-in-the-database
    page, page_last = split_page(list(db.scalars(q.limit(51))), 50)

    # ok: filter-in-the-database
    joined_page, joined_last = split_page(list(db.scalars(q.limit(51)).unique().all()), 50)

    print(active, by_code, page, page_last, joined_page, joined_last)
