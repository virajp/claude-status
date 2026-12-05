#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Run the cargo test suite (code:test)"
# MISE hide=true
# MISE tools={uv="latest", python="latest"}

# USAGE flag "--debug" help="emit debug logs"

import os
import subprocess
import sys


def main():
  # The `test` aggregate runs only the `test:NN-<name>` parts. The suite stays
  # in `code:test`, because CI (`ci.yml`, `release.yml`) calls that task by name.
  flags = ["--debug"] if os.environ.get("usage_debug", "false") == "true" else []
  rc = subprocess.run(["mise", "run", "code:test", *flags], check=False).returncode
  return 128 - rc if rc < 0 else rc


if __name__ == "__main__":
  sys.exit(main())
