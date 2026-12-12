#!/usr/bin/env python3
"""Legacy name of verianvil_cli.py, kept so existing CI scripts keep working."""
import sys

from verianvil_cli import main

if __name__ == "__main__":
    sys.exit(main())
