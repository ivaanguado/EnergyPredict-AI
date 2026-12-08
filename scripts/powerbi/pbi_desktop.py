"""Drive the Power BI Desktop model through Microsoft's Power BI Modeling MCP server.

Talks JSON-RPC over stdio to ``npx @microsoft/powerbi-modeling-mcp`` (Node.js >= 18),
connected to the Analysis Services instance of the Power BI Desktop window that is
currently open. Nothing is saved to the .pbip/.pbix on disk: changes live in the
Desktop session until the user saves.

Usage (from the repository root):
  python scripts/powerbi/pbi_desktop.py port
  python scripts/powerbi/pbi_desktop.py export-tmdl <folder>
  python scripts/powerbi/pbi_desktop.py refresh [--project-root <path>]
  python scripts/powerbi/pbi_desktop.py dax "EVALUATE ROW(\"mae\", [MAE])"
  python scripts/powerbi/pbi_desktop.py tools

Running the server implies accepting its EULA (PBI_MODELING_MCP_ACCEPT_EULA=true).
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

SERVER = "npx -y @microsoft/powerbi-modeling-mcp@latest --start"
PARAMETER_META = '[IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]'


class McpClient:
    """Minimal stdio JSON-RPC client (one server process per instance)."""

    def __init__(self):
        env = dict(os.environ, PBI_MODELING_MCP_ACCEPT_EULA="true")
        self.proc = subprocess.Popen(
            SERVER,
            shell=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            text=True,
            encoding="utf-8",
        )
        self._id = 0
        self._rpc(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "energypredict-pbi", "version": "1.0"},
            },
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, msg):
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def _rpc(self, method, params):
        self._id += 1
        self._send(
            {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}
        )
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("MCP server closed the connection")
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == self._id:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg["result"]

    def tools(self):
        return self._rpc("tools/list", {})["tools"]

    def call(self, tool, **request):
        result = self._rpc(
            "tools/call", {"name": tool, "arguments": {"request": request}}
        )
        texts = []
        for item in result.get("content", []):
            texts.append(item.get("text") or item.get("resource", {}).get("text", ""))
        if result.get("isError"):
            raise RuntimeError("\n".join(texts))
        return "\n".join(texts)

    def close(self):
        self.proc.terminate()


def desktop_port():
    """Port of the most recent Power BI Desktop Analysis Services workspace."""
    base = Path(os.environ["LOCALAPPDATA"]) / "Microsoft"
    candidates = list(
        base.glob(
            "Power BI Desktop*/AnalysisServicesWorkspaces/*/Data/msmdsrv.port.txt"
        )
    )
    if not candidates:
        sys.exit("No running Power BI Desktop instance found (open the report first).")
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    return latest.read_text(encoding="utf-16-le").strip("﻿ \r\n")


def connect():
    client = McpClient()
    client.call(
        "connection_operations",
        operation="Connect",
        connectionString=f"Provider=MSOLAP;Data Source=localhost:{desktop_port()}",
    )
    return client


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("port")
    sub.add_parser("tools")
    exp = sub.add_parser("export-tmdl")
    exp.add_argument("folder", type=Path)
    ref = sub.add_parser("refresh")
    ref.add_argument("--project-root", help="set ProjectRoot (session only) first")
    dax = sub.add_parser("dax")
    dax.add_argument("query")
    args = parser.parse_args()

    if args.cmd == "port":
        print(desktop_port())
        return
    if args.cmd == "tools":
        client = McpClient()
        for tool in client.tools():
            print(tool["name"])
        client.close()
        return

    client = connect()
    try:
        if args.cmd == "export-tmdl":
            folder = args.folder.resolve().as_posix()
            print(
                client.call(
                    "database_operations",
                    operation="ExportToTmdlFolder",
                    tmdlFolderPath=folder,
                )
            )
        elif args.cmd == "refresh":
            if args.project_root:
                root = str(Path(args.project_root).resolve()).replace('"', "")
                client.call(
                    "named_expression_operations",
                    operation="Update",
                    definitions=[
                        {
                            "name": "ProjectRoot",
                            "kind": "M",
                            "expression": f'"{root}" meta {PARAMETER_META}',
                        }
                    ],
                )
            client.call(
                "model_operations", operation="RefreshWithXMLA", refreshType="Full"
            )
            print("Model refreshed.")
        elif args.cmd == "dax":
            print(
                client.call(
                    "dax_query_operations", operation="Execute", query=args.query
                )
            )
    finally:
        client.close()


if __name__ == "__main__":
    main()
