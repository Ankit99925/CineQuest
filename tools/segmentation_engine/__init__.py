"""Compatibility package for direct execution of scripts in ``tools/``.

When Python runs ``tools/example.py`` directly, only ``tools/`` is guaranteed
to be on the import path. Point this package at Cinequest's real
``segmentation_engine`` directory so existing direct tool commands work.
"""

from pathlib import Path


__path__ = [str(Path(__file__).resolve().parents[2] / "segmentation_engine")]
