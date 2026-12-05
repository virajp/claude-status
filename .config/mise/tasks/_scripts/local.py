#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
# MISE description="The functions that this repository's own tasks share"
# MISE hide=true
# MISE tools={uv="latest", python="latest"}

# The release helpers of this repository: the crate version, the target table,
# the asset names, the reproducible archive, the digest lookup, the formula
# renders and the reassemble step. The tasks import it after helpers:
#
#   import local
#
# **It is also a command line, and that is load-bearing.** The release
# workflow's `publish`, `bump-tap` and `publish-npm` jobs install no mise tools,
# so they cannot run a uv script or `mise run`. They run this file with the
# runner's own `python3`:
#
#   python3 .config/mise/tasks/_scripts/local.py <function> [args...]
#
# and `tests/release.rs` and `tests/npm.rs` call it the same way, so the suite
# runs the exact code a release runs. A function that returns a value prints
# it; a refusal prints its reason on stderr and exits 1. Hence the floor of
# Python 3.9 and the standard library only: no `tomllib`, no `helpers`, nothing
# a bare runner's Python lacks.

import hashlib
import os
import re
import shutil
import subprocess
import sys

# The built binary's filename, the same for every target. It used to be a
# fourth column on the table below, carrying `.exe` for the two Windows rows;
# with those gone it was a constant threaded through two consumers that each had
# to remember to ignore it.
BINARY_NAME = "claude-status"

# The supported target, as a `(<rust-triple>, <os>, <cpu>)` row. The os/cpu
# names are npm's spelling, kept after `distribution/01` dropped npm because
# `asset_name` already spoke it and renaming it would rename every published
# asset for nothing.
#
# **Apple Silicon macOS, and nothing else.** This table carried six targets
# once, then two, and now one. Each cut was made on evidence rather than taste:
#
#   - six → two (`macos-only`): four of the six had never had a binary
#     *executed* on them by anyone. A local build proved architecture, not
#     execution, so shipping them was shipping a claim nobody checked.
#   - two → one (`release-fix`): the ecosystem stopped serving Intel macOS.
#     pnpm publishes `darwin-arm64`, `linux-*` and `win32-*` and no macOS x64
#     build at any recent version, so CI could not even install its own tooling
#     on an Intel runner — every binary backend fails identically and no backend
#     swap helps. A target whose build tooling has abandoned it is a gap this
#     repo would own indefinitely.
#
#     **That reason has since lapsed and the cut still stands.**
#     `distribution/01` removed pnpm from the toolchain, so an Intel runner has
#     nothing left to fail to install. What did not change is the bar below: a
#     target costs a native `test` runner and a native `build` runner, and
#     the decision record will not take one back without them. Re-adding
#     darwin-x64 is now a decision about whether it is worth two runners, not a
#     blocked one.
#
# Linux was surveyed before being declined and came back *viable* — credentials
# already degrade off macOS, the crate's platform-specific spots are Unix rather
# than Apple, and TLS pulls in no system library. It costs two native runners, a
# glibc-versus-musl portability floor, and the end of local complete builds: a
# Mac cross-compiles to another Apple slice with a rustup target and cannot
# produce a Linux binary at all. See `docs/decisions.md`, which records the
# Linux survey and why it was declined on cost rather than on feasibility.
#
# Everything that COUNTS targets derives from this table — `target_count`,
# `reassemble`, and the release workflow's collect step, which names both
# the raw asset and the tarball from the row. Two things do NOT, and adding a
# platform back means editing both; nothing here catches a miss:
#
#   1. The `build` AND `test` matrices in `.github/workflows/release.yml` — one
#      runner each, so no artifact reaches a release untested on its own
#      architecture. That rule is why adding a target is expensive, and it is
#      the rule `docs/decisions.md` says must be met before any target comes
#      back.
#   2. The crate itself, in three places — **Windows will not compile** until
#      every one of them goes back behind a `cfg`, and restoring only the first
#      still fails, after a full CI matrix has run:
#        - `spawn_detached` in `src/_shared/proc.rs` calls a Unix API
#          (`process_group`) unconditionally;
#        - that file's `mod shell` test fixtures are now plain `echo`/`false`/
#          `sleep`, their `cmd /C` twin deleted;
#        - `tests/e2e.rs` chmods a `#!/bin/sh` shim through `PermissionsExt`.
#      None of the three blocks Linux; all three block Windows.
#
# **Nothing gates the platform at install time right now.** The `"os"`/`"cpu"`
# fields in the npm manifest were the third item on this list and the thing that
# refused the install off Apple Silicon; `distribution/01` deleted them, and the
# Homebrew formula that replaces them is `distribution/02`'s. Until it lands, a
# non-darwin:arm64 user is told nothing — a knowing window, recorded in that
# cycle's plan rather than patched over with a runtime host check.
SUPPORTED_TARGETS = [
  ("aarch64-apple-darwin", "darwin", "arm64"),
]


def fail(message):
  """Print message on stderr and stop with code 1: a refusal, never a value."""
  print(message, file=sys.stderr, flush=True)
  sys.exit(1)


def crate_version():
  """The crate version, which is the single source of truth for everything
  published: the binary self-reports it, and the release workflow checks the
  tag against it. Deliberately NOT duplicated into a second manifest that could
  drift — which is what a package.json here used to be."""
  out = subprocess.run(["cargo", "pkgid"], check=True, stdout=subprocess.PIPE, text=True).stdout.strip()
  match = re.search(r"[@#]([0-9]+\.[0-9]+\.[0-9]+.*)$", out)
  return match.group(1) if match else out


def supported_targets():
  """The rows of SUPPORTED_TARGETS, as `<triple> <os> <cpu>` lines."""
  return "\n".join(" ".join(row) for row in SUPPORTED_TARGETS)


def target_count():
  """How many binaries a complete release carries. One, today."""
  return len(SUPPORTED_TARGETS)


def asset_name(os_name, cpu):
  """The GitHub release asset filename for a target's os/cpu pair.

  Every target's binary is `claude-status` on disk, so they cannot all be
  uploaded to one release under that name. The os/cpu suffix is what makes them
  distinguishable, and it is the same `<os>-<cpu>` key the checksum manifest
  uses. Two consumers now name a target from it — the raw asset and the
  `.tar.gz` beside it — which is why the tarball derives its name here rather
  than spelling one out in the workflow.
  """
  return f"claude-status-{os_name}-{cpu}"


def reproducible_tar(out, folder, member):
  """A `.tar.gz` whose bytes depend only on what is inside it.

  `distribution/02`'s formula pins this archive's sha256, read out of
  `SHA256SUMS` and committed into another repository. From then on, any re-run
  of the same tag producing different bytes breaks `brew install` for everyone
  — the upload replaces the asset at a stable URL and the run stays green. So
  "same contents, same digest" stops being a nicety and becomes the thing the
  formula rests on.

  Plain `tar` with `-z` cannot promise it. Three things leak in:

    1. the member's mtime, which is whenever this runner happened to build;
    2. the owner and group, `runner`/`docker` on CI and a developer's own
       account locally;
    3. gzip's own header timestamp, which `-z` gives no way to suppress.

  All three are removed here: the mtime is pinned to a fixed instant, ownership
  is zeroed numerically, and gzip is invoked directly so `-n` can drop its
  timestamp and the original filename.

  **`--sort=name` is deliberately absent.** The `release.yml` header worried a
  deterministic archive would be GNU-only and break the collect step when a
  reviewer runs it by hand on macOS, where `tar` is bsdtar. That worry does not
  apply: sorting is meaningless for a single-member archive, and the remaining
  flags are accepted by both — verified on bsdtar 3.5.3, which produces a
  byte-identical archive to the GNU-style invocation, with owner and group
  reported as `0 0`.

  The fixed mtime is 2000-01-01 UTC. Any constant does, but it must not derive
  from the build or the clock, which is the whole point.

  Note this *touches* the staged file. That is build output, and nothing
  downstream reads its mtime — the raw binary asset is shipped by content.
  """
  # 2000-01-01T00:00:00Z.
  fixed = 946684800
  os.utime(os.path.join(folder, member), (fixed, fixed))

  # Both exit codes are read: a failure on the tar side of the pipe still
  # leaves gzip exiting 0, and a truncated archive that reports success is
  # exactly the silent failure this function exists to prevent.
  with open(out, "wb") as archive:
    tar = subprocess.Popen(
      ["tar", "--owner=0", "--group=0", "--numeric-owner", "--format=ustar", "-cf", "-", "-C", folder, member],
      stdout=subprocess.PIPE,
    )
    gzip = subprocess.run(["gzip", "-n"], stdin=tar.stdout, stdout=archive, check=False)
    tar.stdout.close()
    tar_rc = tar.wait()
  if tar_rc != 0 or gzip.returncode != 0:
    fail(f"could not archive {member} into {out}")


def digest_for(manifest, asset):
  """The sha256 of one named asset, read out of a `shasum`-format manifest.

  `distribution/02`'s bump job commits this digest into a formula in another
  repository, so a wrong answer here is not a broken build — it is a broken
  `brew install` for every user, with the release run green behind it.

  **Matched on the whole name, never a substring.** `SHA256SUMS` carries both
  assets for a target, and the raw binary's name is a strict PREFIX of the
  tarball's — `claude-status-darwin-arm64` inside
  `claude-status-darwin-arm64.tar.gz`. `shasum` writes the shorter one first,
  so `grep "$asset" SHA256SUMS | head -1` returns the RAW BINARY's digest for a
  url pointing at the tarball. Well-formed, plausible, and wrong. Hence an
  exact comparison of the name field rather than a pattern.

  The `*` strip handles `shasum`'s binary-mode manifests, which prefix the name.

  **An absent asset fails rather than returning empty.** The lookup is keyed by
  name, so a *renamed* asset yields nothing at all — and an empty `--sha256`
  makes brew fall back to a best-effort download instead of refusing, shipping
  a formula with no integrity check. Nothing offline catches the rename itself:
  `brew audit --strict` exits 0 on a url that 404s, measured. This guard is the
  only thing between that rename and a formula that verifies nothing.
  """
  found = []
  with open(manifest) as f:
    for line in f:
      fields = line.split()
      if not fields:
        continue
      name = fields[-1]
      if name.startswith("*"):
        name = name[1:]
      if name == asset:
        found.append(fields[0])
  digest = "\n".join(found)

  # Catches empty, two matches and anything that is not 64 hex digits — every
  # shape that is not exactly one digest.
  if not digest or re.search(r"[^0-9a-f]", digest):
    fail(f"no unique sha256 for '{asset}' in {manifest}")
  if len(digest) != 64:
    fail(f"sha256 for '{asset}' in {manifest} is {len(digest)} chars, not 64")
  return digest


def render_formula(template, url, digest, out):
  """Render the complete Homebrew formula for a published release.

  **The whole file, not a two-field patch.** The template in `.config/homebrew/`
  is the source; the tap holds a generated copy and nothing there is
  authoritative. Patching two fields in a formula that lived only in the tap
  would leave `desc`, `homepage`, `caveats` and the `depends_on` pair somewhere
  no test in this repo can see, free to drift from the project they describe.
  Overwriting in full every release is what makes drift impossible.

  It follows that the output need not already exist: the first release CREATES
  the tap's formula, so there is no manual seeding step and no one-time state a
  human has to get right.

  **Two fields are substituted, never three.** A `version` line beside a
  version-bearing url is a hard `brew audit` failure — brew scans the version
  out of the url. Measured: adding one took `brew audit` from exit 0 to exit 1,
  "redundant with version scanned from URL".

  **Top-level stanzas only — two spaces of indent, no more.** The `livecheck`
  block carries a `url :stable` of its own, nested one level deeper; matching
  any indent counted it as a second `url` and refused the template.

  **Both must be found exactly once, or nothing is written.** A substitution
  that matched nothing would sail through a render that silently emitted the
  template's own values — publishing the PREVIOUS release's digest under the
  new version's name, with the run green behind it.
  """
  with open(template) as f:
    lines = f.read().splitlines(keepends=True)
  for field in ("url", "sha256"):
    n = sum(1 for line in lines if line.startswith(f"  {field} "))
    if n != 1:
      fail(f"expected exactly one `{field}` line in {template}, found {n}")

  rendered = []
  for line in lines:
    if line.startswith("  url "):
      rendered.append(f'  url "{url}"\n')
    elif line.startswith("  sha256 "):
      rendered.append(f'  sha256 "{digest}"\n')
    else:
      rendered.append(line)

  os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
  with open(f"{out}.new", "w") as f:
    f.write("".join(rendered))
  os.replace(f"{out}.new", out)

  # The arity check proves the lines existed in the template; these prove the
  # new values reached the file on disk.
  with open(out) as f:
    written = f.read()
  if url not in written:
    fail(f"url was not written into {out}")
  if digest not in written:
    fail(f"sha256 was not written into {out}")


def render_formula_api(tap_name, tap_dir, formula_rel, version, url, digest, commit):
  """Render the tap's API metadata for a formula: `api/formula/<name>.json`.

  **This exists for mise, not for brew.** `brew` never reads it. mise's
  `bootstrap packages` resolves `brew:virajp/tap/claude-status` by fetching
  this file from the tap's `HEAD` first, and only when it is absent falls back
  to evaluating the formula with its own Ruby shim. That shim cannot resolve
  this formula: it infers the version from the url's basename alone, and
  `claude-status-darwin-arm64.tar.gz` carries none — brew scans the whole path
  and finds it in `/v1.1.9/`. The one line that would satisfy the shim, an
  explicit `version`, is the one `brew audit` refuses (see `render_formula`).
  Publishing the metadata brew would have generated is the way out that changes
  neither the formula nor the audit.

  The shape is formulae.brew.sh's, cut down to what mise reads. Three fields
  are load-bearing beyond the obvious version and url pair: `ruby_source_path`,
  `ruby_source_checksum` and `tap_git_head`, which together let mise fetch the
  formula at a pinned commit and verify it before running its `install`. So
  **the commit must already contain the formula this file describes** — which
  is why the bump job commits the formula first and this file second.

  `tap` is not decoration: mise writes it into the keg's install receipt and
  reads it back to match the keg to `brew:<tap>/<name>` on upgrade and prune.
  Without it the keg is recorded as homebrew/core's, and never upgrades.
  """
  formula = os.path.join(tap_dir, formula_rel)
  if not os.path.isfile(formula):
    fail(f"no formula at {formula} to describe")
  if not version:
    fail("an empty version would publish metadata mise cannot install")
  # A full sha, not a ref: mise fetches `<commit>/<formula_rel>` from
  # raw.githubusercontent.com, and `HEAD` there is the very drift this pins
  # against.
  if not commit or re.search(r"[^0-9a-f]", commit):
    fail(f"'{commit}' is not a commit sha; mise fetches the formula at that commit")
  if len(commit) != 40:
    fail(f"'{commit}' is {len(commit)} chars, not a full 40-char commit sha")

  # The formula's own digest: the same sha256 `SHA256SUMS` is written with.
  with open(formula, "rb") as f:
    formula_digest = hashlib.sha256(f.read()).hexdigest()

  name = os.path.basename(formula_rel)
  if name.endswith(".rb"):
    name = name[: -len(".rb")]
  out = os.path.join(tap_dir, "api", "formula", f"{name}.json")
  os.makedirs(os.path.dirname(out), exist_ok=True)
  with open(f"{out}.new", "w") as f:
    f.write(
      "{\n"
      f'  "name": "{name}",\n'
      f'  "tap": "{tap_name}",\n'
      f'  "versions": {{ "stable": "{version}" }},\n'
      '  "revision": 0,\n'
      '  "keg_only": false,\n'
      '  "dependencies": [],\n'
      '  "build_dependencies": [],\n'
      '  "bottle": {},\n'
      f'  "urls": {{ "stable": {{ "url": "{url}", "checksum": "{digest}" }} }},\n'
      f'  "ruby_source_path": "{formula_rel}",\n'
      f'  "ruby_source_checksum": {{ "sha256": "{formula_digest}" }},\n'
      f'  "tap_git_head": "{commit}"\n'
      "}\n"
    )
  os.replace(f"{out}.new", out)


def reassemble():
  """Put CI's downloaded build artifacts back where the collect step expects
  them.

  Each build job uploads one binary as `claude-status-<target>`, and the
  release workflow downloads them all flat into `artifacts/`. This puts them
  back under `target/<triple>/release/`, which is the ONLY thing that creates
  the path the release workflow's collect step copies and tars from — delete
  this and the release job fails before it ever reaches `gh release create`.

  **The flat layout and the per-target filename are one decision, not two.**
  This used to read `artifacts/binary-<target>/claude-status`, because
  `download-artifact` nested each artifact under its own name. It stopped doing
  that for a pattern matching a single artifact, and `v1.1.0` failed here. The
  workflow now flattens explicitly and names each file for its target, so the
  path below depends on nothing outside this repository.

  `reassembles_the_layout_the_release_workflow_downloads` in `tests/release.rs`
  runs this against that layout, which is the only thing that would catch the
  pair drifting apart again.

  The `chmod` below is load-bearing for the same reason: upload-artifact drops
  the executable bit, and nothing else restores it, so without it the release
  ships a binary — and a tarball containing one — that cannot be run.

  Driven by SUPPORTED_TARGETS, so adding a platform is a one-line change in
  one place rather than an edit here as well. Paths are relative to the
  working directory, which is the checkout in CI.
  """
  for target, _os, _cpu in SUPPORTED_TARGETS:
    folder = os.path.join("target", target, "release")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, BINARY_NAME)
    shutil.copyfile(os.path.join("artifacts", f"{BINARY_NAME}-{target}"), dest)
    os.chmod(dest, 0o755)
    print(f"  restored {dest}", flush=True)


# The command line: each name is the function of the same name.
COMMANDS = {
  "binary_name": lambda: BINARY_NAME,
  "crate_version": crate_version,
  "supported_targets": supported_targets,
  "target_count": target_count,
  "asset_name": asset_name,
  "reproducible_tar": reproducible_tar,
  "digest_for": digest_for,
  "render_formula": render_formula,
  "render_formula_api": render_formula_api,
  "reassemble": reassemble,
}


def main(argv):
  if not argv or argv[0] not in COMMANDS:
    fail(f"usage: local.py <{'|'.join(COMMANDS)}> [args...]")
  try:
    result = COMMANDS[argv[0]](*argv[1:])
  except TypeError as error:
    fail(f"{argv[0]}: {error}")
  if result is not None:
    print(result, flush=True)
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
