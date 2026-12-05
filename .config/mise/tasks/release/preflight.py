#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Check a release can be cut from here before the tag is pushed"
# MISE tools={uv="latest", python="latest"}

# The local mirror of `release.yml`'s gates, run before the tag exists.
#
# Every check below is one the workflow also makes. The workflow is the
# authority — this task cannot be skipped into a broken release, because CI
# still refuses one. What it buys is *when* the failure lands: a tag that fails
# `verify` has already been pushed, and un-pushing a tag is worse than not
# cutting it. This says no while saying no is still free.
#
# It writes nothing and tags nothing. `release:claude-status:prod` runs it
# before `release:binary`, which cuts the tag.

import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402

RELEASE_BRANCH = "main"


def git(*args):
  """Run git. Returns (code, stdout without the last line break)."""
  result = subprocess.run(["git", *args], check=False, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
  return result.returncode, result.stdout.rstrip("\n")


def first_version(path, pattern):
  """The first capture of pattern on a line of path, or empty."""
  try:
    with open(path) as f:
      for line in f:
        match = re.search(pattern, line)
        if match:
          return match.group(1)
  except OSError:
    pass
  return ""


def main():
  root = os.environ["MISE_PROJECT_ROOT"]
  failed = False

  def fail(message):
    nonlocal failed
    helpers.print_error(f"  FAIL  {message}")
    failed = True

  def ok(message):
    helpers.print_success(f"  ok    {message}")

  helpers.print_header("Release preflight")

  # 1 — the branch. `release.yml` refuses a tag whose commit is not contained in
  # `main`, so a tag cut anywhere else is a release that fails after it exists.
  code, branch = git("symbolic-ref", "--quiet", "--short", "HEAD")
  branch = branch if code == 0 else "<detached>"
  if branch == RELEASE_BRANCH:
    ok(f"on {RELEASE_BRANCH}")
  else:
    fail(f"on {branch}, not {RELEASE_BRANCH} — merge develop into {RELEASE_BRANCH} first")

  # 2 — a clean tree. A tag names a commit, so anything uncommitted is not in
  # the release however finished it feels.
  if not git("status", "--porcelain")[1]:
    ok("working tree clean")
  else:
    fail("working tree is dirty — commit or stash before tagging")

  # 3 — the two manifests agree. `publish-npm` cannot republish a version, so a
  # forgotten bump in npm/package.json fails the publish against a release that
  # is otherwise complete.
  cargo_version = first_version(f"{root}/Cargo.toml", r'^version *= *"([^"]*)"')
  npm_version = first_version(f"{root}/npm/package.json", r'"version" *: *"([^"]*)"')
  if cargo_version and cargo_version == npm_version:
    ok(f"Cargo.toml and npm/package.json both at {cargo_version}")
  else:
    fail(
      f"version mismatch — Cargo.toml {cargo_version or '<unreadable>'}, "
      f"npm/package.json {npm_version or '<unreadable>'}"
    )

  # 4 — the tag is free. npm refuses a republish and the release already
  # exists, so a reused tag is the one failure with no clean recovery.
  tag = f"v{cargo_version}"
  if cargo_version and git("rev-parse", "--verify", "--quiet", f"refs/tags/{tag}")[0] == 0:
    fail(f"{tag} already exists locally")
  elif cargo_version and git("ls-remote", "--tags", "origin", tag)[1]:
    fail(f"{tag} already exists on origin")
  else:
    ok(f"{tag} is free")

  # 5 — pushed. The tag is resolved on the server, so a local-only commit would
  # be released as whatever origin has instead.
  if git("rev-parse", "--verify", "--quiet", f"origin/{RELEASE_BRANCH}")[0] == 0:
    code, ahead = git("rev-list", "--count", f"origin/{RELEASE_BRANCH}..HEAD")
    if code != 0 or ahead == "0":
      ok(f"HEAD is on origin/{RELEASE_BRANCH}")
    else:
      fail(f"HEAD is ahead of origin/{RELEASE_BRANCH} — push before tagging")
  else:
    fail(f"no origin/{RELEASE_BRANCH} to compare against — fetch first")

  helpers.print_newline()
  if failed:
    helpers.print_error("Not ready to release.")
    return 1
  helpers.print_success(f"Ready to release {tag}.")
  return 0


if __name__ == "__main__":
  sys.exit(main())
