"""Loop forever so the stage's wall-clock timeout must terminate the runner."""


def build(c, brief) -> None:
    """Run until terminated. Example: ``build(c, brief)``."""
    print("before infinite loop")
    while True:
        pass
