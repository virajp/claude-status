#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Regenerate schemas/claude-status.schema.json from the config types"
# MISE dir="{{ config_root }}"
# MISE tools={uv="latest", python="latest"}

# USAGE flag "--check" help="fail if the committed schema has drifted, instead of rewriting it"

import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402


def main():
  os.chdir(os.environ["MISE_PROJECT_ROOT"])
  check = os.environ.get("usage_check") == "true"

  # `--features schema` is the whole reason this is a task rather than a plain
  # `cargo run`: the feature is off by default so the released binary carries no
  # `schemars` (cycle criterion 8), which also means the generator target does
  # not exist without it — `required-features` in Cargo.toml skips the bin
  # outright.
  command = ["cargo", "run", "--quiet", "--features", "schema", "--bin", "schema"]
  if check:
    helpers.print_header("Checking the JSON schema for drift ...")
    command += ["--", "--check"]
  else:
    helpers.print_header("Generating the JSON schema ...")
  rc = helpers.tool(*command).returncode
  if rc != 0:
    return rc
  helpers.print_success("Schema is in step with the config types" if check else "Schema written")
  return 0


if __name__ == "__main__":
  sys.exit(main())
