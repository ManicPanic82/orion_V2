"""PyInstaller entry script for the Orion resident (elevated service)."""

from orion.resident.main import main

raise SystemExit(main())
