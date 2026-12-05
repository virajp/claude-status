#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Run the golden tests (cargo test --test golden)"
# MISE hide=true
# MISE tools={uv="latest", python="latest"}

# USAGE flag "--debug" help="emit debug logs"

import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402


def main():
  os.chdir(os.environ["MISE_PROJECT_ROOT"])
  verbose = ["--verbose"] if os.environ.get("usage_debug") == "true" else []

  helpers.print_header("Running golden tests (cargo test --test golden) ...")

  # `--features schema`, as `code:test` uses, so the two tasks share one build.
  return helpers.tool("cargo", "test", "--features", "schema", "--test", "golden", *verbose).returncode


if __name__ == "__main__":
  sys.exit(main())
