#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
# MISE description="Lint the Rust crate with clippy"
# MISE hide=true
# MISE tools={uv="latest", python="latest"}

# USAGE flag "--all" help="lint the crate even when no Rust file is uncommitted"
# USAGE flag "--debug" help="emit debug logs"
# USAGE flag "--fix" help="apply clippy's fixes first"
# USAGE arg "[files]" var=#true help="the files to check; the default is the uncommitted files"
# FILES include="*.rs Cargo.toml Cargo.lock"

import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, f"{os.environ['MISE_PROJECT_ROOT']}/.config/mise/tasks/_scripts")
import helpers  # noqa: E402


def flag(name):
  """Whether the # USAGE flag name is set."""
  return os.environ.get(f"usage_{name}", "false") == "true"


def clippy(*args):
  """Run cargo clippy on the crate; a failure stops the task with its code."""
  verbose = ["--verbose"] if flag("debug") else []
  manifest = f"{os.environ['MISE_PROJECT_ROOT']}/Cargo.toml"
  rc = helpers.tool("cargo", "clippy", "--manifest-path", manifest, "--all-targets", *verbose, *args).returncode
  if rc != 0:
    sys.exit(rc)


def main():
  if not helpers.gate_tool("cargo", "rust"):
    return 0
  os.chdir(os.environ["MISE_PROJECT_ROOT"])

  # Rust lint is whole-crate: clippy cannot lint one file, and a change to one
  # file can break another. So the file list only decides WHETHER to run — with
  # --all, or with any Rust file or manifest among the files.
  args = [f"--{name}" for name in ("all", "debug", "fix") if flag(name)]
  file_list = helpers.gate_files(__file__, *args, *helpers.usage_files())
  try:
    if os.path.getsize(file_list) == 0:
      return 0
  finally:
    os.remove(file_list)

  if flag("fix"):
    helpers.print_header("Linting (clippy --fix) ...")
    clippy("--fix", "--allow-dirty", "--allow-staged")

  # Warnings are errors: the render path must not accumulate lint debt, and the
  # gates are the only thing enforcing it.
  #
  # Twice, because the two builds are different code. The bare pass is what
  # `cargo build --release` compiles — the shipped binary, with no `schemars`
  # anywhere in it. The `--features schema` pass is the author-time generator,
  # which `--all-targets` alone would never reach: `required-features` skips the
  # `schema` bin and `#[cfg(feature = "schema")]` skips the module.
  helpers.print_header("Linting (clippy) ...")
  clippy("--", "-D", "warnings")
  helpers.print_subheader("Linting (clippy --features schema) ...")
  clippy("--features", "schema", "--", "-D", "warnings")
  return 0


if __name__ == "__main__":
  sys.exit(main())
