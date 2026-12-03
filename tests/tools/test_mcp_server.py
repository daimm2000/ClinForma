import anyio
import pytest
from mcp import Client

from clinforma.mcp_server import server
from clinforma.tools.client import ToolClient
from clinforma.tools.lookup_codes import lookup_codes

pytestmark = pytest.mark.demo_data

TOOL_NAMES = {"lookup_codes", "run_aces", "build_timeline"}


def test_in_process_server_lists_three_tools_and_answers():
    async def go():
        async with Client(server) as client:
            tools = await client.list_tools()
            names = {t.name for t in tools.tools}
            res = await client.call_tool("lookup_codes", {"query": "creatinine", "limit": 3})
            return names, res

    names, res = anyio.run(go)
    assert names == TOOL_NAMES
    assert res.structured_content["matches"][0]["code"] == lookup_codes("creatinine", limit=3)["matches"][0]["code"]


@pytest.mark.parametrize("backend", ["local", "mcp"])
def test_tool_client_backends_agree(backend):
    with ToolClient(backend=backend) as tc:
        assert set(tc.list_tools()) == TOOL_NAMES
        out = tc.call("lookup_codes", {"query": "creatinine", "limit": 3})
        assert out["matches"][0]["code"] == lookup_codes("creatinine", limit=3)["matches"][0]["code"]
        bad = tc.call("run_aces", {"config_yaml": "predicates: {", "dataset": "demo"})
        assert bad["ok"] is False


def test_tool_client_rejects_unknown_tool():
    with ToolClient(backend="local") as tc:
        with pytest.raises(KeyError):
            tc.call("rm_rf", {})
