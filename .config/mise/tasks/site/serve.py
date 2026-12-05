#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Serve the documentation site locally with live reload"
# MISE dir="{{ config_root }}"
# MISE depends=["site:assets"]
# MISE tools={uv="latest", python="latest"}

# USAGE flag "--port <port>" help="port to bind (default 1111)"
# USAGE flag "--open" help="open the site in the default browser"
# USAGE flag "--drafts" help="include pages marked draft"

# Development only. `site:build` is what CI and the deploy run; nothing
# automated ever calls this.
#
# `depends=["site:assets"]` for the same reason `site:build` has it: `zola
# serve` serves `static/` straight off disk, and without the staged schema and
# defaults the config generator page would load and then fetch two 404s. The
# copies are refreshed on every run, so editing the schema and restarting the
# server is enough — live reload does not watch `schemas/`.
#
# Deliberately NOT `--store-html`. By default `zola serve` keeps the rendered
# HTML in memory and only writes assets to `site/public/`, so a preview cannot
# leave a half-written tree behind for `site:build` to trip over. The directory
# is gitignored either way, but "the thing I served" and "the thing that ships"
# staying separate is worth the one flag not passed.
#
# The bound interface is left at zola's default of 127.0.0.1. This serves an
# unauthenticated preview of unreleased documentation; binding it to 0.0.0.0
# would publish that to every machine on the network, and there is no reason to
# reach for it.

import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402


def main():
  root = os.environ["MISE_PROJECT_ROOT"]
  os.chdir(root)
  port = os.environ.get("usage_port", "") or "1111"
  flags = []
  if os.environ.get("usage_open") == "true":
    flags.append("--open")
  if os.environ.get("usage_drafts") == "true":
    flags.append("--drafts")

  helpers.print_header(f"Serving the site on http://127.0.0.1:{port} (Ctrl-C to stop) ...")
  helpers.print_yellow("  Live reload is on — edit anything under site/ and the page refreshes.")

  # `--base-url` is pinned to the loopback address the server actually answers
  # on. Without it every absolute URL the templates emit — the stylesheet, the
  # screenshot, every nav link — is built from the production `base_url` in
  # site/config.toml, so a local preview quietly loads the deployed site's
  # assets and its nav walks you off the machine. `zola serve` appends the port
  # itself.
  command = [
    "zola",
    "--root",
    f"{root}/site",
    "serve",
    "--interface",
    "127.0.0.1",
    "--port",
    port,
    "--base-url",
    "127.0.0.1",
    *flags,
  ]
  try:
    return helpers.tool(*command).returncode
  except KeyboardInterrupt:
    return 130


if __name__ == "__main__":
  sys.exit(main())
