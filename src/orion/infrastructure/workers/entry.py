"""Generic capability worker entrypoint.

Invoked by :class:`orion.infrastructure.workers.runner.ProcessWorker` as::

    python -m orion.infrastructure.workers.entry <module>:<func> --args-json <json>

Imports the module, calls the function with the decoded args dict, and
prints the result as one JSON object on stdout. Exit code is 0 only when
the capability reports success, so the resident can distinguish a clean
run from a crash even if the JSON is missing.
"""

from __future__ import annotations

import argparse
import importlib
import json
from typing import Any


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orion-worker")
    parser.add_argument("entrypoint", help="<module>:<func>")
    parser.add_argument("--args-json", default="{}")
    args = parser.parse_args(argv)

    module_name, _, func_name = args.entrypoint.partition(":")
    if not module_name or not func_name:
        print(json.dumps({"success": False, "error": f"Bad entrypoint {args.entrypoint!r}"}))
        return 2
    module = importlib.import_module(module_name)
    function = getattr(module, func_name)
    decoded: dict[str, Any] = json.loads(args.args_json)
    result = function(decoded)
    print(
        json.dumps(
            {
                "success": bool(result.success),
                "exit_code": int(result.exit_code),
                "output": result.output,
                "error": result.error,
            }
        )
    )
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
