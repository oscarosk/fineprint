"""Build dist/fineprint.mcpb: a one-click Claude Desktop extension (MCP Bundle, uv runtime).

    python scripts/build_mcpb.py

Claude Desktop installs it by double-click (or Settings > Extensions > Advanced settings > Install Extension). The
bundle carries Fine Print's source and a pyproject.toml; Claude Desktop's uv runtime installs the dependencies.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "fineprint.mcpb"


def version() -> str:
    return re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)


def deps() -> list[str]:
    block = re.search(r"^dependencies\s*=\s*\[(.*?)\]", (ROOT / "pyproject.toml").read_text(), re.S | re.M).group(1)
    return re.findall(r'"([^"]+)"', block) + ["anthropic>=0.40"]


def manifest() -> dict:
    return {
        "manifest_version": "0.4",
        "name": "fineprint",
        "display_name": "Fine Print",
        "version": version(),
        "description": "Reads equipment quotes, prices what their terms will really cost, and drafts what to ask each vendor.",
        "long_description": "Fine Print levels electrical-equipment quotes for a buyer: every term read with page, line and "
                            "quote; escalation priced from official price indices as scenarios; tariff exposure; scope gaps; "
                            "a provisional award with the one question that settles it; draft letters. Rules only by "
                            "default ($0, nothing leaves your computer). Add an Anthropic API key to also read with a model.",
        "author": {"name": "Fine Print"},
        "repository": {"type": "git", "url": "https://github.com/oscarosk/fineprint"},
        "homepage": "https://github.com/oscarosk/fineprint",
        "server": {
            "type": "uv",
            "entry_point": "src/server.py",
            "mcp_config": {
                "command": "uv",
                "args": ["run", "--directory", "${__dirname}", "src/server.py"],
                "env": {"ANTHROPIC_API_KEY": "${user_config.anthropic_api_key}"},
            },
        },
        "user_config": {
            "anthropic_api_key": {
                "type": "string", "title": "Anthropic API key (optional)", "sensitive": True, "required": False,
                "description": "Only for model-assisted reading. Leave empty to read with the rules alone ($0).",
            },
        },
        "tools_generated": True,
        "compatibility": {"platforms": ["darwin", "win32", "linux"], "runtimes": {"python": ">=3.10"}},
        "keywords": ["procurement", "quotes", "bid leveling", "escalation", "contracts"],
        "license": "MIT",
    }


def build() -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        b = Path(tmp)
        (b / "src").mkdir()
        shutil.copytree(ROOT / "fineprint", b / "src" / "fineprint", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (b / "src" / "server.py").write_text(
            '"""Fine Print MCP server, started by Claude Desktop."""\n'
            "import os\nimport sys\n\n"
            "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
            "if not os.environ.get('ANTHROPIC_API_KEY', '').startswith('sk-'):\n"
            "    os.environ.pop('ANTHROPIC_API_KEY', None)  # an empty or unfilled setting means rules only\n\n"
            "from fineprint.mcp_server import main  # noqa: E402\n\nsys.exit(main())\n", encoding="utf-8")
        dl = ",\n    ".join(f'"{d}"' for d in deps())
        (b / "pyproject.toml").write_text(
            f'[project]\nname = "fineprint-desktop"\nversion = "{version()}"\nrequires-python = ">=3.10"\n'
            f"dependencies = [\n    {dl},\n]\n\n[tool.uv]\npackage = false\n", encoding="utf-8")
        (b / "manifest.json").write_text(json.dumps(manifest(), indent=2), encoding="utf-8")
        (b / "README.md").write_text("Fine Print for Claude Desktop. Source: https://github.com/oscarosk/fineprint\n", encoding="utf-8")
        OUT.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(b.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(b).as_posix())
    return OUT


if __name__ == "__main__":
    print(build())
