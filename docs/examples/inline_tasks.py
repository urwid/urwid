#!/usr/bin/env python

"""Run the inline_tasks.py example below some shell output, paused, to take its documentation screenshots."""

from __future__ import annotations

import real_inline_tasks

print("$ ls")
print("README.md  docs  examples  pyproject.toml  src  tests")
print("$ ./inline_tasks.py")
real_inline_tasks.main(["--paused"])
