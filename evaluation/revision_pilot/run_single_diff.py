"""Score each anonymized introduction once with the frozen product reader."""

if __name__ == "__main__" and not __package__:
    from _standalone import package

    __package__ = package()

from .runner import cli

if __name__ == "__main__":
    cli(("A",))
