"""Shared Node executable for the existing offline browser harness."""

import pytest

from tests.web.node_harness import require_node


@pytest.fixture(scope="session")
def node():
    return require_node()
