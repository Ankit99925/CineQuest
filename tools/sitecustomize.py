"""Make direct Cinequest tool execution resolve project-local packages.

Python imports ``sitecustomize`` during startup. When a script inside
``tools/`` is executed directly, that directory is the first import location;
adding its parent preserves the project's established
``python tools/name.py`` command style.
"""

import sys
from pathlib import Path


PROJECT_ROOT = str(Path(__file__).resolve().parents[1])

if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
