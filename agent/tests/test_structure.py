import re
from pathlib import Path
from typing import get_args, get_type_hints

from agent import api
from backend import models

AGENT = Path(__file__).parent.parent
URL_OR_PATH = re.compile(r"httpx|https?://|[\"']/\w")


def test_only_the_api_module_calls_the_backend():
    for module in AGENT.glob("*.py"):
        if module.name != "api.py":
            assert not URL_OR_PATH.search(module.read_text()), module.name


def test_the_harness_and_tools_keep_to_their_own_modules():
    names = sorted(module.name for module in AGENT.glob("*.py"))
    assert names == ["__init__.py", "__main__.py", "api.py", "harness.py", "tools.py"]
    tools = (AGENT / "tools.py").read_text()
    assert "from agent import api\n" in tools
    assert "harness" not in tools


def test_the_api_modules_values_match_the_backends():
    pairs = [
        (api.Status, models.Status),
        (api.DocumentName, models.DocumentName),
        (api.DecisionKind, models.DecisionKind),
        (api.StepKind, models.StepKind),
    ]
    for ours, theirs in pairs:
        assert list(get_args(ours)) == [value.value for value in theirs]
    todo_status = get_type_hints(api.Todo)["status"]
    assert get_args(todo_status) == get_args(models.TodoStatus)
