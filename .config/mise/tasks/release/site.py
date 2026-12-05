#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Cut and push the next site-v<N> tag, from main, when the site changed"
# MISE dir="{{ config_root }}"
# MISE tools={uv="latest", python="latest"}

# The task of `release:site:prod` ([release.site.prod] in
# .config/bootstrap/repo.toml). Nothing here is a second gate: `gate` in
# site.yml still refuses a tag whose commit is not on `main`, so a wrong run
# here fails loudly there rather than deploying.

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
    helpers.print_error(f"  not on {RELEASE_BRANCH} — site.yml refuses a site tag cut anywhere else")
    return 1

  # `site-v*` is a plain counter — nothing in the number is derived from the
  # binary's version, so the next one is simply one past the highest that
  # exists. Cut only when `site/` changed since that tag: a site deploy nothing
  # asked for is a production deploy nobody reviewed.
  tags = subprocess.run(["git", "tag", "-l", "site-v*"], check=True, stdout=subprocess.PIPE, text=True).stdout
  numbers = [int(m.group(1)) for m in (re.fullmatch(r"site-v(\d+)", t) for t in tags.split()) if m]
  last = max(numbers, default=0)
  next_tag = f"site-v{last + 1}"

  changed = last == 0 or (
    subprocess.run(
      ["git", "diff", "--quiet", f"site-v{last}", "HEAD", "--", "site/", "assets/statusline.png"],
      check=False,
      stderr=subprocess.DEVNULL,
    ).returncode
    != 0
  )
  if not changed:
    helpers.print_success(f"site/ unchanged since site-v{last} — no site tag cut")
    return 0

  helpers.print_header(f"Tagging {next_tag}")
  must("git", "tag", "-a", next_tag, "-m", next_tag)
  must("git", "push", "origin", next_tag)
  helpers.print_success(f"Pushed {next_tag}")
  return 0


if __name__ == "__main__":
  sys.exit(main())
