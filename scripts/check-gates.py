#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Backward-compatibility shim for Tutor v10's canonical validator.

Forwards all CLI arguments and exit codes directly to scripts/check-workspace.py.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


def main() -> int:
    target = Path(__file__).resolve().with_name("check-workspace.py")
    spec = importlib.util.spec_from_file_location("check_workspace", target)
    if spec is None or spec.loader is None:
        print(f"ERROR unable to load {target}", file=sys.stderr)
        return 2
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return int(module.main(sys.argv[1:]))


if __name__ == "__main__":
    sys.exit(main())
