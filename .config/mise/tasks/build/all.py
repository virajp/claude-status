#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Build every published target"
# MISE dir="{{ config_root }}"
# MISE depends=["build:clean"]
# MISE tools={uv="latest", python="latest"}

# USAGE flag "--debug" help="emit debug logs"

import os
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402
import local  # noqa: E402


def main():
  os.chdir(os.environ["MISE_PROJECT_ROOT"])
  debug = ["--debug"] if os.environ.get("usage_debug") == "true" else []

  # There is one thing to build. This task used to build the binary and then
  # stage an npm package beside it, and check the two agreed on a version;
  # `distribution/01` deleted the package, and the check with it — one artifact
  # cannot disagree with itself.
  #
  # It is kept rather than folded away because `build:all` is the name
  # CONTRIBUTING points people at, and because the day a second artifact returns
  # it belongs here rather than inside `build:statusline`.
  helpers.print_header("Building every published target ...")
  rc = subprocess.run(["mise", "run", "build:statusline", *debug], check=False).returncode
  if rc != 0:
    return rc

  version = local.crate_version()
  helpers.print_success(f"claude-status {version}: built into target/<triple>/release/.")
  helpers.print_yellow(f"  Releasing is CI's job — push a v{version} tag.")
  return 0


if __name__ == "__main__":
  sys.exit(main())
