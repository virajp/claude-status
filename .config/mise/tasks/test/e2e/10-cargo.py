#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Run the end-to-end tests (cargo test --test e2e)"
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

  helpers.print_header("Running end-to-end tests (cargo test --test e2e) ...")

  # The same guard as `code:test`: no test reaches the real spend endpoint.
  if not os.environ.get("CLAUDE_STATUS_SPEND_URL"):
    os.environ["CLAUDE_STATUS_SPEND_URL"] = "http://127.0.0.1:1/never"

  # `--features schema`, as `code:test` uses, so the two tasks share one build.
  return helpers.tool("cargo", "test", "--features", "schema", "--test", "e2e", *verbose).returncode


if __name__ == "__main__":
  sys.exit(main())
