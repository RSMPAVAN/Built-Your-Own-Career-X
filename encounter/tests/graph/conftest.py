import pytest

from navura_core.contract import Brief, BriefField
from navura_core.graph_runtime import GraphRuntime


def make_brief(name: str = "Test Guest", **fields) -> Brief:
    return Brief(guest_name=BriefField(value=name, source="user"),
                 **{k: BriefField(value=v, source="user") for k, v in fields.items()})


@pytest.fixture
def make_rt(tmp_path):
    made = []

    def _make(**options) -> GraphRuntime:
        rt = GraphRuntime("encounter", db_path=tmp_path / "enc.db", root=tmp_path,
                          decisions_path=tmp_path / "DECISIONS.md", options=options)
        made.append(rt)
        return rt
    yield _make
    for rt in made:
        rt.close()


@pytest.fixture
def rt(make_rt):
    return make_rt()


def new_episode(rt: GraphRuntime, eid: str = "20261212-test-guest", **brief_fields) -> str:
    rt.create_episode(eid, make_brief(**brief_fields))
    return eid


@pytest.fixture
def new_ep():
    return new_episode


@pytest.fixture
def brief_factory():
    return make_brief
