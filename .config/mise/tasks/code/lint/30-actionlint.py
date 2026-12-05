#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Lint the GitHub workflows with actionlint"
# MISE hide=true
# MISE tools={uv="latest", python="latest"}

# USAGE flag "--all" help="lint the workflows even when none is uncommitted"
# USAGE flag "--debug" help="emit debug logs"
# USAGE flag "--fix" help="accepted and ignored: actionlint has no fixes"
# USAGE arg "[files]" var=#true help="the files to check; the default is the uncommitted files"
# FILES include=".github/workflows/*.yml .github/workflows/*.yaml"

# The release workflow is the least-tested code in the repo — it runs on a tag,
# so a mistake is found by cutting a release. actionlint reads it statically,
# and shells out to shellcheck for every `run:` block.
#
# Suppressions live in `.github/actionlint.yaml` rather than as flags here, so
# the pre-commit hook and this task cannot drift apart. That file explains the
# two it carries and when to delete them.

import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402


def flag(name):
  """Whether the # USAGE flag name is set."""
  return os.environ.get(f"usage_{name}", "false") == "true"


def main():
  if not helpers.gate_tool("actionlint", "actionlint"):
    return 0
  os.chdir(os.environ["MISE_PROJECT_ROOT"])

  # The list decides only whether to run. A bare `actionlint` lints every
  # workflow, as the old `code:lint` did.
  args = [f"--{name}" for name in ("all", "debug", "fix") if flag(name)]
  file_list = helpers.gate_files(__file__, *args, *helpers.usage_files())
  try:
    if os.path.getsize(file_list) == 0:
      return 0
  finally:
    os.remove(file_list)

  helpers.print_header("Linting the workflows (actionlint) ...")
  verbose = ["-verbose"] if flag("debug") else []
  return helpers.tool("actionlint", *verbose).returncode


if __name__ == "__main__":
  sys.exit(main())
