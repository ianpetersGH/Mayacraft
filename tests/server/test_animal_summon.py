"""Animal summoning tests: a fake console whose chunks load late, batching and cleanup."""

import pytest

from mayacraft.server import animals


class FakeConsole:
    """Chunks answer block tests as unloaded until `delay` probes after their area is added."""

    def __init__(self, delay=2, summon_ok=True):
        self.sent, self.log, self.areas, self.probes = [], [], {}, 0
        self.delay, self.summon_ok = delay, summon_ok

    def send(self, command):
        self.sent.append(command)
        words = command.split()
        if words[:2] == ["tickingarea", "add"]:
            self.areas[words[8]] = (int(words[2]) >> 4, int(words[4]) >> 4)
        elif words[:2] == ["tickingarea", "remove"]:
            self.areas.pop(words[2])
        elif words[0] == "testforblock":
            self.probes += 1
            loaded = (int(words[1]) >> 4, int(words[3]) >> 4) in self.areas.values()
            ready = loaded and self.probes > self.delay
            self.log.append("Successfully found the block at" if ready else "outside of the world")
        elif words[0] == "summon":
            self.log.append(animals.SUMMONED if self.summon_ok else "Unable to summon object")

    def read_since(self, since):
        lines, self.log = self.log, []
        return lines


def test_summons_each_animal_after_its_chunks_load_and_removes_areas():
    console = FakeConsole()
    wanted = [["cat", 1, -40, 1, "Mittens"], ["cow", 40, -40, 1, ""], ["pig", 2, -40, 3, ""]]
    assert animals.summon(console.send, console.read_since, wanted, sleep=lambda s: None) == 3
    summons = [c for c in console.sent if c.startswith("summon")]
    assert summons == ['summon cat "Mittens" 1 -40 1', "summon cow 40 -40 1", "summon pig 2 -40 3"]
    first_summon = console.sent.index(summons[0])
    assert all("tickingarea add" not in c for c in console.sent[first_summon:])
    assert console.areas == {}


def test_more_chunks_than_a_batch_use_several_rounds():
    console = FakeConsole(delay=0)
    wanted = [["sheep", 16 * n, -40, 0, ""] for n in range(animals.BATCH + 2)]
    assert animals.summon(console.send, console.read_since, wanted, sleep=lambda s: None) == 10
    adds = [c for c in console.sent if c.startswith("tickingarea add")]
    assert len(adds) == animals.BATCH + 2 and console.areas == {}


def test_chunks_that_never_load_time_out_and_still_clean_up():
    console = FakeConsole(delay=10**9)
    with pytest.raises(TimeoutError):
        animals.summon(
            console.send,
            console.read_since,
            [["cat", 0, -40, 0, ""]],
            sleep=lambda s: None,
            timeout_s=0,
        )
    assert console.areas == {} and not any(c.startswith("summon") for c in console.sent)


def test_failed_summons_are_not_counted():
    console = FakeConsole(delay=0, summon_ok=False)
    assert (
        animals.summon(
            console.send, console.read_since, [["cat", 0, -40, 0, ""]], sleep=lambda s: None
        )
        == 0
    )
