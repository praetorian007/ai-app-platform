"""Splitting a page from the one extra row that shows another page follows (the template's 21-api.md, Pagination).

A list endpoint's query asks for one row more than the page holds, `LIMIT limit + 1`, so the database says
whether another page follows. `split_page` separates that row:

    rows, last = split_page(list(session.scalars(stmt.limit(limit + 1))), limit)
    next_cursor = None if last is None else encode_cursor(last)

The query already did the filtering, ordering and limiting, so nothing is filtered here, and the Semgrep
rule `filter-in-the-database` does not report it, as it does `len()` or indexing on the rows a query read.
"""


def split_page[T](rows: list[T], limit: int) -> tuple[list[T], T | None]:
    """A page of at most `limit` rows, and the page's last row when another page follows, else None.

    `rows` are what a query limited to `limit + 1` returned, in the list's order.
    """
    if len(rows) <= limit:
        return rows, None
    return rows[:limit], rows[limit - 1]
