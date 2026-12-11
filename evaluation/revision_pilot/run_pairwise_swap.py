"""Compare the same pair in two orders with independent receipts."""

if __name__ == "__main__" and not __package__:
    from _standalone import package

    __package__ = package()

from .runner import cli

if __name__ == "__main__":
    cli(("B",))
