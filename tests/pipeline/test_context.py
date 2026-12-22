"""Job context events and the shared LLM exchange path contract."""

from datetime import UTC, datetime

from mayacraft.config import Config
from mayacraft.models import BuildRequest, Event
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider


def test_context_carries_inputs_and_emits_event(tmp_path):
    events: list[Event] = []
    provider = FakeProvider([])
    request = BuildRequest("a castle")
    ctx = JobContext(tmp_path, Config(), provider, events.append, request=request)
    before = datetime.now(UTC)
    ctx.emit("plan", "progress", "Planning", {"attempt": 1})
    after = datetime.now(UTC)
    event = events[0]
    assert ctx.job_dir == tmp_path and ctx.provider is provider and ctx.request is request
    assert event.to_dict() | {"ts": None} == {
        "ts": None,
        "stage": "plan",
        "status": "progress",
        "message": "Planning",
        "data": {"attempt": 1},
    }
    assert before <= datetime.fromisoformat(event.ts) <= after
    assert datetime.fromisoformat(event.ts).utcoffset().total_seconds() == 0
    assert provider.calls == []


def test_context_without_sink_is_side_effect_free(tmp_path):
    job_dir = tmp_path / "unused"
    ctx = JobContext(job_dir, Config(), FakeProvider([]), request=BuildRequest("test"))
    ctx.emit("run", "done", "Finished")
    assert not job_dir.exists()
