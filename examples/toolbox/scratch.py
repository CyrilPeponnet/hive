"""A toolbox to try: files in the folder it runs in, and nothing outside it.

Offered one per person, each person's assistants share a folder, and no one else's:

    hive tools add scratch --each person -- python3 examples/toolbox/scratch.py
    hive access grant tools/scratch alex --write

Then connect an assistant to URL/tools/scratch/mcp. It needs the mcp library (pip install mcp), as Hive does.
"""

import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

HERE = Path.cwd().resolve()
READS = ToolAnnotations(read_only_hint=True)  # these read: Read only leaves them; write_file changes things
MOST = 200_000  # characters a file may hold
server = MCPServer("scratch", instructions=f"Files in a folder of {os.environ.get('HIVE_PERSON', 'your')}'s own: list, read and write them. "
                                           "Nothing outside it is reached.")


def inside(name: str) -> Path:
    path = (HERE / name).resolve()
    if path == HERE or HERE not in path.parents:
        raise ToolError(f"{name}: a file in the folder, by its name; nothing outside it")
    return path


@server.tool(annotations=READS)
def list_files() -> str:
    """The files in the folder, with their sizes."""
    files = sorted(p for p in HERE.rglob("*") if p.is_file())
    return "\n".join(f"{p.relative_to(HERE)}  {p.stat().st_size} bytes" for p in files) or "No files yet."


@server.tool(annotations=READS)
def read_file(name: str) -> str:
    """A file's text, by its name in the folder."""
    path = inside(name)
    if not path.is_file():
        raise ToolError(f"no file named {name}: list_files shows them")
    return path.read_text()


@server.tool()
def write_file(name: str, text: str) -> str:
    """Write a file in the folder (made or replaced): its name, and its whole text."""
    if len(text) > MOST:
        raise ToolError(f"{len(text)} characters: {MOST} at most")
    path = inside(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return f"Wrote {name}: {len(text)} characters"


if __name__ == "__main__":
    server.run()
