"""Player position: parsing BDS's querytarget answer."""

from mayacraft.server.position import player_position

ANSWER = (
    '[2026-10-14 19:02:11:000 INFO] [{"dimension":0,"id":-4294967295,'
    '"position":{"x":-12.5,"y":71.62,"z":40.3},"uniqueId":"-4294967295","yRot":91.5}]'
)


def ask(lines, timeout_s=0.0):
    sent = []
    found = player_position(sent.append, lambda since: lines, sleep=lambda s: None,
                            timeout_s=timeout_s)  # fmt: skip
    assert sent == ["querytarget @a"]
    return found


def test_first_target_position_is_floored():
    assert ask(["Running AutoCompaction...", ANSWER]) == (-13, 71, 40)


def test_nobody_online_or_no_answer_is_none():
    assert ask(["No targets matched selector"]) is None
    assert ask(["[INFO] [not json position", "[]"]) is None
    assert ask([]) is None
