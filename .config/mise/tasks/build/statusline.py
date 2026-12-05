#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Build the statusline binary for every published target and smoke-test it"
# MISE dir="{{ config_root }}"
# MISE depends=["build:clean"]
# MISE tools={uv="latest", python="latest"}

# USAGE flag "--debug" help="emit debug logs"
# USAGE flag "--target <target>" help="build one Rust target triple instead of every one"

# One task, both published targets. There used to be two — a `native` that built
# the host slice and smoke-tested it, and a `cross` that built the whole table
# without running anything. With the supported set down to macOS the split
# stopped paying for itself: the host is always one of the rows, so building
# the table and then executing the host slice is strictly what both did.
#
# Everything lands in `target/<triple>/release/`, which is where `reassemble`
# in `_scripts/local.py` and the release workflow's collect step look. Nothing
# writes the bare `target/release/` path any more — the plain
# `cargo build --release` in the readme's from-source escape hatch is the only
# thing that produces it, and no task reads it.
#
# CI builds each target on a runner that natively matches it, so the loop below
# is the local path; the workflow passes `--target` and gets one row. The
# published targets are macOS, and Apple ships both slices of the system
# libraries — so on a Mac each one is either the host or a plain `rustup target
# add` away, with no cross toolchain, no linker to arrange and no C archiver to
# hunt down. That is the whole reason the supported set is what it is; see
# `SUPPORTED_TARGETS` in `_scripts/local.py`.
#
# On any other host this task cannot build anything, and says so rather than
# emitting a partial set.

import os
import platform
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402
import local  # noqa: E402


def must(*cmd, **kwargs):
  """Run a tool of mise; a failure stops the task with its code."""
  result = helpers.tool(*cmd, **kwargs)
  if result.returncode != 0:
    sys.exit(result.returncode)
  return result


def host_target():
  out = must("rustc", "-vV", stdout=subprocess.PIPE, text=True).stdout
  for line in out.splitlines():
    if line.startswith("host:"):
      return line.split()[1]
  return ""


def build_one(target, verbose):
  helpers.tool("rustup", "target", "add", target, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

  if target == host_target():
    helpers.print_wait(f"  {target} (native) ... ")
  else:
    # The other macOS arch cross-compiles with nothing but the rustup target —
    # Apple ships both slices of the system libraries.
    helpers.print_wait(f"  {target} (apple cross) ... ")
  must("cargo", "build", "--release", "--target", target, *verbose, stdout=subprocess.DEVNULL)

  binary = f"target/{target}/release/{local.BINARY_NAME}"
  if not os.path.isfile(binary):
    helpers.print_newline()
    helpers.print_error(f"no binary at {binary}")
    sys.exit(1)
  helpers.print_success()
  kind = subprocess.run(["file", "-b", binary], check=False, stdout=subprocess.PIPE, text=True).stdout.strip()
  helpers.print_yellow(f"      {kind}")


def smoke_test(binary):
  """Proves the artifact runs, not merely that it exists — and only for the host
  slice, because that is the one this machine can execute. The other arch is
  proven the same way on its own CI runner, which is the point of the build
  matrix in the release workflow."""
  # `--version` is the one output of this binary a script may parse, and this
  # check is one of its two consumers — the release workflow runs the identical
  # comparison on the artifact it is about to publish. A build that cannot
  # answer it with the bare crate version is a broken build.
  helpers.print_subheader(f"Smoke-testing {binary} ...")
  result = subprocess.run([f"./{binary}", "--version"], check=False, stdout=subprocess.PIPE, text=True)
  if result.returncode != 0:
    sys.exit(result.returncode)
  reported = result.stdout.strip()
  expected = local.crate_version()
  if reported != expected:
    helpers.print_error(f"Binary reports {reported}, Cargo.toml says {expected}")
    sys.exit(1)

  # And that it renders without reaching the network. A closed port stands in
  # for the spend endpoint.
  helpers.print_subheader("Rendering a sample bar ...")
  env = {**os.environ, "CLAUDE_STATUS_SPEND_URL": "http://127.0.0.1:1/never"}
  sample = '{"model":{"display_name":"Opus 5"},"cost":{"total_cost_usd":1.5}}'
  result = subprocess.run(
    [f"./{binary}", "--statusline"], input=sample, text=True, env=env, stdout=subprocess.DEVNULL, check=False
  )
  if result.returncode != 0:
    sys.exit(result.returncode)
  helpers.print_success(f"Built claude-status {reported} for {platform.machine()}.")


def main():
  os.chdir(os.environ["MISE_PROJECT_ROOT"])
  verbose = ["--verbose"] if os.environ.get("usage_debug") == "true" else []
  wanted = os.environ.get("usage_target", "")

  if platform.system() != "Darwin":
    helpers.print_error("claude-status ships macOS binaries only, and they need a Mac to build.")
    helpers.print_warn("Cross-compiling to Apple targets needs the macOS SDK, which is not redistributable.")
    helpers.print_warn("CI builds each target on a native macOS runner; see .github/workflows/release.yml.")
    return 1

  version = local.crate_version()
  helpers.print_header(f"Building claude-status {version} ...")

  triples = [row[0] for row in local.SUPPORTED_TARGETS]
  if wanted:
    # Validated against the table rather than passed straight to cargo. The
    # removed Windows and Linux branches used to name the cause and the fix when
    # a target could not be built; without them an unsupported triple would
    # print "(apple cross)" and die in a raw linker error that explains nothing.
    # An exact comparison, never a pattern: a value like `.*` must not pass the
    # guard and reach `cargo --target` and the `target/<t>/release` path.
    if wanted not in triples:
      helpers.print_error(f"{wanted} is not a published target.")
      helpers.print_warn("claude-status ships macOS only. Published targets:")
      for triple in triples:
        print(f"    {triple}", flush=True)
      helpers.print_warn("The list lives in .config/mise/tasks/_scripts/local.py; see docs/decisions.md.")
      return 1
    build_one(wanted, verbose)
  else:
    for triple in triples:
      build_one(triple, verbose)

  # The host slice is the only one this machine can run. When `--target` named
  # the other arch there is nothing to smoke-test, and saying so beats staying
  # silent.
  host = host_target()
  if not wanted or wanted == host:
    smoke_test(f"target/{host}/release/{local.BINARY_NAME}")
  else:
    helpers.print_warn(f"Skipped the smoke test: {wanted} does not run on this {host} host.")

  helpers.print_success("Build done.")
  return 0


if __name__ == "__main__":
  sys.exit(main())
