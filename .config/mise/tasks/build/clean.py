#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Clean the build artifacts"
# MISE tools={uv="latest", python="latest"}

import os
import shutil
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402


def main():
  helpers.print_header("Cleaning build artifacts")
  # Relative to the folder mise runs the task in, as it always was.
  if os.path.isdir("target"):
    shutil.rmtree("target")
  helpers.print_success()
  return 0


if __name__ == "__main__":
  sys.exit(main())
