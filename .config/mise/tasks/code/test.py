#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Run the test suite (cargo test, with the schema feature)"
# MISE dir="{{ config_root }}"
# MISE depends=["site:assets"]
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

  helpers.print_header("Running tests (cargo test) ...")

  # `--features schema` and not a bare `cargo test`.
  #
  # The feature adds `JsonSchema` derives and the generator; it changes no
  # runtime behaviour, so this is a strict superset of the default-feature suite.
  # It is what makes two things true that a bare `cargo test` would leave false:
  #
  # 1. `tests/schema.rs`'s drift check is `#[cfg(feature = "schema")]` — without
  #    the feature it does not run, and CI (`release.yml` calls this task and
  #    nothing else) would gate on nothing.
  # 2. The feature-gated code is *compiled*. `code:lint:20-clippy` also runs a
  #    `--features schema` pass, but that is a lint; this is what type-checks
  #    the derives as the tests use them.
  #
  # The default-feature build is still covered: `code:lint:20-clippy`'s bare
  # `cargo clippy --all-targets` and the release build both run without it.

  # Never let a test reach the real spend endpoint: the macOS keychain is not
  # scoped by $HOME, so a stray fetch is both a privacy leak and a 429 the user
  # wears for half an hour. The e2e suite sets this per-invocation too; this is
  # the belt to that pair of braces.
  if not os.environ.get("CLAUDE_STATUS_SPEND_URL"):
    os.environ["CLAUDE_STATUS_SPEND_URL"] = "http://127.0.0.1:1/never"

  rc = helpers.tool("cargo", "test", "--features", "schema", *verbose).returncode
  if rc != 0:
    return rc
  helpers.print_success("Tests done")
  return 0


if __name__ == "__main__":
  sys.exit(main())
