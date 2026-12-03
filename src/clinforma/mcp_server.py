"""MCP server exposing ClinForma's three tools over stdio (mcp 2.3.0, ``MCPServer``).

Run: python -m clinforma.mcp_server
Tools: lookup_codes, run_aces, build_timeline (plain functions in ``clinforma.tools``).
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from clinforma.tools import aces_runner, timelines
from clinforma.tools import lookup_codes as lc

server = MCPServer(
    name="clinforma",
    instructions=(
        "Tools for defining EHR prediction tasks over the public MIMIC-IV demo in MEDS format: "
        "search the code vocabulary, run ACES task configs, and build synthetic patient timelines. "
        "No tool returns credentialed data."
    ),
)


@server.tool(name="lookup_codes", description=lc.lookup_codes.__doc__)
def lookup_codes(query: str, limit: int = 20, prefix: str | None = None) -> dict[str, Any]:
    return lc.lookup_codes(query, limit=limit, prefix=prefix)


@server.tool(name="run_aces", description=aces_runner.run_aces.__doc__)
def run_aces(config_yaml: str, dataset: str = "demo", max_rows: int = 20) -> dict[str, Any]:
    return aces_runner.run_aces(config_yaml, dataset=dataset, max_rows=max_rows)


@server.tool(name="build_timeline", description=timelines.build_timeline.__doc__)
def build_timeline(patients: list[dict[str, Any]], out_path: str | None = None) -> dict[str, Any]:
    return timelines.build_timeline(patients, out_path=out_path)


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
