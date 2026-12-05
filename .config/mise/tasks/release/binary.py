#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Cut and push the v<version> tag of the binary, from main"
# MISE dir="{{ config_root }}"
# MISE tools={uv="latest", python="latest"}

# The task of `release:claude-status:prod` ([release.claude-status.prod] in
# .config/bootstrap/repo.toml), which runs `release:preflight` first. Nothing
# here is a second gate: `verify` in release.yml still refuses a tag whose
# commit is not on `main`, so a wrong run here fails loudly there rather than
# shipping. The tag names the version in Cargo.toml, so no version is typed.

import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402

RELEASE_BRANCH = "main"


def must(*cmd):
  rc = subprocess.run(list(cmd), check=False).returncode
  if rc != 0:
    sys.exit(rc)


def main():
  os.chdir(os.environ["MISE_PROJECT_ROOT"])
  result = subprocess.run(
    ["git", "symbolic-ref", "--quiet", "--short", "HEAD"], check=False, stdout=subprocess.PIPE, text=True
  )
  branch = result.stdout.strip() if result.returncode == 0 else "<detached>"
  if branch != RELEASE_BRANCH:
    helpers.print_error(f"  not on {RELEASE_BRANCH} — preflight should have caught this")
    return 1

  version = ""
  with open("Cargo.toml") as f:
    for line in f:
      match = re.match(r'^version *= *"([^"]*)"', line)
      if match:
        version = match.group(1)
        break
  if not version:
    helpers.print_error("Cargo.toml carries no version")
    return 1
  tag = f"v{version}"

  helpers.print_header(f"Tagging {tag}")
  must("git", "tag", "-a", tag, "-m", tag)
  must("git", "push", "origin", tag)
  helpers.print_success(f"Pushed {tag}")
  return 0


if __name__ == "__main__":
  sys.exit(main())
