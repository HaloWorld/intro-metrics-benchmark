"""Hash-bound local inputs for replaying historical development reports."""

from .data import LOCAL, bound_file, read

INPUTS = LOCAL / "archive-research-pr1/inputs"


def archive_selections():
    return read(bound_file(
        INPUTS, "fulltext-selections.json",
        "4f10451168a10981785e626a699654b958d1e64715c56e890ba8c7ddc6cee483",
    ))


def engineering_measurements():
    return read(bound_file(
        INPUTS, "engineering-measurements.json",
        "1f3a0e01cb0350a6a1c09d38a49a6dd3a3c34e66a98604044d2350d4e8341fe3",
    ))
