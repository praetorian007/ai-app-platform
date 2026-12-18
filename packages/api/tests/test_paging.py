"""Splitting a page from the extra row a list query reads (paging.py)."""

import pytest

from ai_app_platform.paging import split_page


@pytest.mark.parametrize("rows", [[], ["a"], ["a", "b"]], ids=["none", "fewer-than-the-limit", "exactly-the-limit"])
def test_a_page_that_ends_the_list_has_no_last_row(rows: list[str]) -> None:
    assert split_page(rows, 2) == (rows, None)


def test_the_extra_row_is_left_out_and_the_pages_last_row_given() -> None:
    assert split_page(["a", "b", "c"], 2) == (["a", "b"], "b")


def test_a_page_of_one_gives_its_only_row() -> None:
    assert split_page(["a", "b"], 1) == (["a"], "a")
