"""Configured desktop entry point for the existing EnvPath server."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from holosim import envpath

MAX_CONFIG_BYTES = 8192


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate configuration field.")
        result[key] = value
    return result


def _path(value, suffix, bundle):
    if type(value) is not str or not value or not Path(value).is_absolute():
        raise ValueError("Storage paths must be absolute.")
    path = Path(value).resolve()
    if path.suffix.lower() != suffix or path.is_relative_to(bundle):
        raise ValueError(f"Select a {suffix} file outside the application directory.")
    if path.exists() and not path.is_file():
        raise ValueError("Storage path must name a file.")
    return path


def _port(value):
    if type(value) is not int or not 1 <= value <= 65535:
        raise ValueError("Ports must be integers from 1 through 65535.")
    return str(value)


def launch_arguments(config: Path, bundle: Path) -> list[str]:
    """Read local configuration only; do not create or select implicit data."""
    with config.open("rb") as stream:
        raw = stream.read(MAX_CONFIG_BYTES + 1)
    if len(raw) > MAX_CONFIG_BYTES:
        raise ValueError("Configuration exceeds 8 KiB.")
    value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object)
    required = {"chain_file", "projects_file", "model", "port"}
    optional = {"internet_search", "internet_open", "searxng_port"}
    if type(value) is not dict or not required <= value.keys() <= required | optional:
        raise ValueError("Invalid configuration fields.")
    bundle = bundle.resolve()
    chain = _path(value["chain_file"], ".jsonl", bundle)
    projects = _path(value["projects_file"], ".sqlite3", bundle)
    if chain.exists() and projects.exists() and chain.samefile(projects):
        raise ValueError("Chain and project database must be distinct files.")
    model = value["model"]
    if (type(model) is not str or not model.strip() or len(model) > 200
            or any(ord(character) < 32 for character in model)):
        raise ValueError("Select an installed Ollama model.")
    args = [f"--chain-file={chain}", f"--projects-file={projects}",
            f"--model={model}", f"--port={_port(value['port'])}"]
    search = value.get("internet_search")
    if "internet_search" in value:
        if search not in ("searxng", "brave"):
            raise ValueError("Unsupported internet search provider.")
        args.append(f"--internet-search={search}")
    if "searxng_port" in value:
        if search != "searxng":
            raise ValueError("SearXNG port requires SearXNG search.")
        args.append(f"--searxng-port={_port(value['searxng_port'])}")
    if type(value.get("internet_open", False)) is not bool:
        raise ValueError("Internet source retrieval must be a boolean.")
    if value.get("internet_open"):
        args.append("--internet-open")
    return args


def main(argv=None) -> int:
    bundle = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
              else Path(__file__).resolve().parents[1])
    parser = argparse.ArgumentParser(description="Holo/Sim — configured EnvPath desktop launcher")
    parser.add_argument("--config", type=Path, default=bundle / "HoloSim.json")
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args(argv)
    try:
        args = launch_arguments(options.config, bundle)
        if options.no_browser:
            args.append("--no-browser")
        envpath.main(args)
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Holo/Sim could not start: {exc}", file=sys.stderr)
        print(f"Check configuration at {options.config}.", file=sys.stderr)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        print("Holo/Sim rejected the EnvPath configuration.", file=sys.stderr)
    if getattr(sys, "frozen", False) and not options.no_browser and sys.stdin.isatty():
        try:
            input("Press Enter to close.")
        except (EOFError, KeyboardInterrupt):
            pass
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
