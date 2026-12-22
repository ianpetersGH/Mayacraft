"""Request more address space than the fixture memory cap permits."""


def build(c, brief) -> None:
    """Allocate one GiB under a smaller cap. Example: ``build(c, brief)``."""
    print("before over-allocation")
    bytearray(1024**3)
