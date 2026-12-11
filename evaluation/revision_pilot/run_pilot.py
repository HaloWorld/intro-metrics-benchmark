"""Plan or run the two primary arms against one shared budget."""

if __name__ == "__main__" and not __package__:
    from _standalone import package

    __package__ = package()

from .runner import cli

if __name__ == "__main__":
    cli(("A", "B"))
