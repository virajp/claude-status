//! **The release archive is byte-reproducible.**
//!
//! A Homebrew formula pins a `sha256`. `distribution/02` will read that digest
//! out of `SHA256SUMS` and commit it into a formula in another repository. From
//! that moment, any re-run of the same tag that produces different bytes breaks
//! `brew install` for everyone, with nothing in the run to signal it —
//! `--clobber` replaces the asset at a stable URL and reports success.
//!
//! `tar -czf` cannot give that guarantee. It embeds the member's mtime, the
//! owner and group of whoever ran it, and gzip stamps its own timestamp into the
//! header. Two runs from identical bytes therefore produce two digests. That was
//! measured, not assumed: the same binary tarred twice, seconds apart, yields
//! different sha256s while the binary's own digest is unchanged.
//!
//! The Rust build itself **is** reproducible — rebuilding after `touch`ing a
//! source yields a byte-identical binary — so normalising the archive is
//! sufficient. Nothing else in the pipeline contributes drift.
//!
//! This file pins the helper that does the normalising, `reproducible_tar` in
//! `_scripts/local.py`, by running it, and pins that the release workflow
//! actually calls it.

use std::path::PathBuf;
use std::process::Command;

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn read(rel: &str) -> String {
    let path = root().join(rel);
    std::fs::read_to_string(&path).unwrap_or_else(|e| panic!("{} is missing or unreadable: {e}", path.display()))
}

/// The release helpers of `_scripts/local.py`, as shell functions of the same
/// names, so a snippet calls them the way the release workflow does: each one
/// runs `python3 local.py <name> <args>`.
fn local_functions() -> String {
    let lib = root().join(".config/mise/tasks/_scripts/local.py");
    [
        "binary_name",
        "crate_version",
        "supported_targets",
        "target_count",
        "asset_name",
        "reproducible_tar",
        "digest_for",
        "render_formula",
        "render_formula_api",
        "reassemble",
    ]
    .iter()
    .map(|f| format!("{f}() {{ python3 '{}' {f} \"$@\"; }}\n", lib.display()))
    .collect()
}

/// Run a bash snippet with the helpers of `_scripts/local.py` defined, from a
/// scratch directory.
///
/// `bash` and not `sh`: the release workflow's steps are bash, and they call
/// the helpers the same way.
fn bash(script: &str, cwd: &std::path::Path) -> std::process::Output {
    Command::new("bash")
        .arg("-c")
        .arg(format!("set -e\n{}{script}", local_functions()))
        .current_dir(cwd)
        .output()
        .expect("bash runs")
}

/// **Two archives of the same bytes are the same archive.**
///
/// The controls are the point. A test that only asserts equality passes just as
/// well when the harness is broken and both digests are empty, so this also
/// proves the comparison can see a *difference* — change the content and the
/// digest must move.
#[test]
fn the_release_archive_is_byte_identical_across_runs() {
    let dir = tempfile::TempDir::new().expect("a temp dir");
    let src = dir.path().join("stage");
    std::fs::create_dir_all(&src).expect("stage dir");
    std::fs::write(src.join("claude-status"), b"#!/bin/sh\necho hi\n").expect("fake binary");

    let out = bash(
        r#"
        # Two archives of identical content, with the member's mtime and the
        # ambient umask deliberately different between them — the exact drift
        # `tar -czf` would bake in.
        TZ=UTC touch -t 202001010000.00 stage/claude-status
        reproducible_tar one.tar.gz stage claude-status
        TZ=UTC touch -t 209901011111.11 stage/claude-status
        reproducible_tar two.tar.gz stage claude-status
        shasum -a 256 one.tar.gz two.tar.gz | awk '{print $1}'

        # CONTROL: different content must produce a different digest, or the
        # comparison above proves nothing.
        printf 'different\n' > stage/claude-status
        reproducible_tar three.tar.gz stage claude-status
        shasum -a 256 three.tar.gz | awk '{print $1}'
        "#,
        dir.path(),
    );

    assert!(
        out.status.success(),
        "the helper failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );

    let digests: Vec<&str> = std::str::from_utf8(&out.stdout).expect("utf8").lines().collect();
    assert_eq!(digests.len(), 3, "expected three digests, got {digests:?}");
    assert!(
        !digests[0].is_empty(),
        "the harness produced an empty digest — it is not measuring anything"
    );

    assert_eq!(
        digests[0], digests[1],
        "two archives of identical bytes differ — a re-run of a tag would break every pinned formula"
    );
    assert_ne!(
        digests[1], digests[2],
        "changing the archived content did not change the digest — this comparison cannot fail, so its passing means nothing"
    );
}

/// The archive still puts the binary at the root, executable.
///
/// Reproducibility is worthless if it is reproducibly wrong. `bin.install`
/// reads the archive root and nothing else, and a 644 member ships a formula
/// that installs something the user cannot run.
#[test]
fn the_reproducible_archive_keeps_the_binary_executable_at_its_root() {
    let dir = tempfile::TempDir::new().expect("a temp dir");
    let src = dir.path().join("stage");
    std::fs::create_dir_all(&src).expect("stage dir");
    std::fs::write(src.join("claude-status"), b"#!/bin/sh\n").expect("fake binary");

    let out = bash(
        r#"
        chmod 755 stage/claude-status
        reproducible_tar a.tar.gz stage claude-status
        tar -tvf a.tar.gz
        "#,
        dir.path(),
    );

    assert!(
        out.status.success(),
        "listing failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    let listing = String::from_utf8_lossy(&out.stdout);

    assert!(
        listing.contains("claude-status"),
        "the member is not named `claude-status`: {listing}"
    );
    assert!(
        !listing.contains('/'),
        "the archive has a directory prefix — `bin.install` reads the root only: {listing}"
    );
    assert!(
        listing.contains("rwxr-xr-x"),
        "the archived binary is not executable: {listing}"
    );
}

/// **The workflow uses the helper rather than a bare `tar -czf`.**
///
/// The helper existing is not the guarantee; the release path calling it is.
/// This is the assertion that fails if someone reintroduces `tar -czf` in the
/// collect step, which would restore the drift silently.
#[test]
fn the_release_workflow_archives_through_the_reproducible_helper() {
    let workflow = read(".github/workflows/release.yml");

    assert!(
        workflow.contains("reproducible_tar"),
        "the collect step no longer calls `reproducible_tar` — the archive is drifting again"
    );

    let collect = workflow
        .split("Collect the release assets")
        .nth(1)
        .expect("the collect step exists");
    let collect = collect.split("- name:").next().expect("the step body ends");

    // Comments stripped before the scan. The step's own prose explains what it
    // stopped doing and names the construct to do so; matching on that would
    // make the guard fire on an accurate comment, and force the next author to
    // write around the test rather than say the true thing.
    let code: String = collect
        .lines()
        .map(|l| l.split('#').next().unwrap_or(""))
        .collect::<Vec<_>>()
        .join("\n");

    assert!(
        !code.contains("tar -c"),
        "the collect step archives with a bare `tar`, which embeds mtime, owner and a gzip timestamp: {code}"
    );
}

/// The helper is shared, not duplicated into the workflow.
///
/// The asset *name* is already a silent contract with the formula — nothing in
/// `brew audit`, `brew style` or `brew bump-formula-pr` fetches a URL, so a
/// wrong name is clean at every gate and surfaces as a 404 in front of the
/// first user. The archiving rule has the same shape, so it lives in one file
/// that both the workflow and a local review read.
#[test]
fn the_reproducible_helper_lives_beside_the_other_release_shell() {
    let local = read(".config/mise/tasks/_scripts/local.py");
    assert!(
        local.contains("def reproducible_tar("),
        "`reproducible_tar` is not defined in _scripts/local.py — the workflow and a local review would drift apart"
    );
}

/// **The step between the build and the release had no test at all, and a
/// version bump walked straight through the gap.**
///
/// `reassemble` in `_scripts/local.py` is the only thing that creates `target/<triple>/release/`
/// in the `publish` job, and everything downstream — the tarball, the digests,
/// the formula's `sha256` — is built from what it puts there. Its input layout
/// is decided by `actions/download-artifact`, which is to say by a third party:
/// v4 nested each artifact under its own name, v8 extracts a pattern matching a
/// single artifact flat instead. `v1.1.0` failed on exactly that, in `publish`,
/// after `verify`, `test` and `build` had all gone green.
///
/// Nothing in the suite ran this script, so the only thing that could catch the
/// script and the workflow disagreeing was cutting a tag. This runs it against
/// the layout the workflow actually produces.
///
/// **The control is the second half.** Asserting the binary arrives proves
/// little on its own — a script that ignored its input entirely would pass if
/// the file happened to exist. So the content is distinctive and checked, and
/// the executable bit is checked too: `upload-artifact` drops it, `chmod 755`
/// here is what restores it, and a release that ships a non-executable binary
/// inside a tarball is broken in a way no other gate looks at.
#[test]
fn reassembles_the_layout_the_release_workflow_downloads() {
    use std::os::unix::fs::PermissionsExt as _;

    let dir = tempfile::TempDir::new().expect("a temp dir");
    let target = "aarch64-apple-darwin";

    // The layout `merge-multiple: true` produces: every artifact flat in
    // `artifacts/`, each file named for its target by the staging step.
    let artifacts = dir.path().join("artifacts");
    std::fs::create_dir_all(&artifacts).expect("artifacts dir");
    let staged = artifacts.join(format!("claude-status-{target}"));
    std::fs::write(&staged, "not really a binary, but distinctive").expect("staged binary");
    // Deliberately not executable — the real artifact arrives this way.
    std::fs::set_permissions(&staged, std::fs::Permissions::from_mode(0o644)).expect("chmod");

    // Run from the scratch directory, which is where the helper's own relative
    // `artifacts/` and `target/` paths must resolve.
    let out = bash("reassemble", dir.path());
    assert!(
        out.status.success(),
        "the reassemble step failed:\nstdout: {}\nstderr: {}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr),
    );

    let restored = dir
        .path()
        .join("target")
        .join(target)
        .join("release")
        .join("claude-status");
    let body =
        std::fs::read_to_string(&restored).unwrap_or_else(|e| panic!("{} was not created: {e}", restored.display()));
    assert_eq!(
        body, "not really a binary, but distinctive",
        "the wrong file was copied"
    );

    let mode = std::fs::metadata(&restored).expect("metadata").permissions().mode();
    assert_eq!(
        mode & 0o111,
        0o111,
        "the executable bit was not restored — the tarball would ship an unrunnable binary"
    );
}

/// Return one job's YAML body from `release.yml`.
fn job(workflow: &str, name: &str) -> String {
    let after = workflow
        .split(&format!("\n  {name}:\n"))
        .nth(1)
        .unwrap_or_else(|| panic!("no `{name}` job in release.yml"));
    // A job ends at the next top-level (two-space) key.
    let mut body = String::new();
    for line in after.lines() {
        let is_next_job = !line.starts_with("    ") && line.starts_with("  ") && line.trim_end().ends_with(':');
        if is_next_job {
            break;
        }
        // Comments stripped. These steps explain what they stopped doing and
        // name the construct to do it, so a scan that read the prose would pass
        // on a comment alone — which is exactly what happened when this was
        // first written: deleting `install: false` left the guard green,
        // because the comment above it still said the words.
        body.push_str(line.split('#').next().unwrap_or(""));
        body.push('\n');
    }
    body
}

/// **`publish` installs nothing, because it uses nothing.**
///
/// It runs `reassemble` (the runner's own `python3`), the collect step (bash, `shasum`,
/// `tar`) and `gh`. It nonetheless used to install rust — with clippy and
/// rustfmt — and zola, on a runner that needs neither.
///
/// That is a failure surface placed *after* `test` and `build` have spent their
/// minutes and produced an artifact: a death there is a green build with no
/// release. It is also the exact shape of the 2026-08-22 failure, where
/// `mise-action` died installing `pnpm` before any repo command ran.
#[test]
fn the_publish_job_installs_no_tools() {
    let workflow = read(".github/workflows/release.yml");
    let publish = job(&workflow, "publish");

    assert!(
        publish.contains("mise-action"),
        "the publish job no longer pins a mise version at all — this test assumes the action is present with install disabled"
    );
    assert!(
        publish.contains("install: false"),
        "the publish job installs tools it never uses; every one is a way for a finished build to fail before it is released"
    );
}

/// **`publish` still installs nothing.**
///
/// The sibling guard that required `install_args` on the cargo jobs is gone.
/// Scoping those installs looked like a cheap risk reduction and was not: three
/// runs of the same commit, minutes apart, produced clippy twice and not the
/// third, with rustup resyncing a `minimal` toolchain at lint time. A release
/// gate that fails at random is worse than an extra tool download, so the
/// declared set is installed again.
///
/// `publish` is different and keeps its `install: false`: it genuinely runs no
/// mise-provided tool — bash, `shasum`, `tar`, `gh` — and it has now succeeded
/// that way on a real release.
/// **A manual dispatch cannot invent a tag.**
///
/// The tag/crate agreement gate is wrapped in `if ref_type = tag`, and a
/// `workflow_dispatch` runs against a *branch*, so the gate is skipped
/// entirely. `publish` then computes the tag from `Cargo.toml` and
/// `gh release create` **creates a tag that nobody pushed**, pointing at the
/// dispatched ref.
///
/// Dispatching from `main` today would therefore publish `v0.1.0` with no human
/// having tagged it — and, once a formula pins the digest, replace a live
/// release's assets with a fresh build.
#[test]
fn a_manual_dispatch_cannot_publish_a_release() {
    let workflow = read(".github/workflows/release.yml");
    let publish = job(&workflow, "publish");

    assert!(
        publish.contains("github.ref_type") || publish.contains("REF_TYPE"),
        "the publish job does not check what kind of ref it is running against, so a workflow_dispatch can create a tag out of thin air"
    );
}

/// **Release notes are generated from the commits, not by GitHub.**
///
/// `--generate-notes` produced 74 characters for `v0.1.0` — a bare changelog
/// link. It has nothing to enumerate here: there was no prior tag to diff, and
/// this repository merges locally rather than through pull requests, which is
/// the input GitHub's generator actually reads.
///
/// `.config/git-conventional-commits.yaml` already describes exactly the
/// changelog this project wants — headlines per commit type, commit and issue
/// URLs, and which types are worth listing. It had never been used for
/// anything but validating commit messages.
///
/// The notes are built in `verify` rather than `publish`, for two reasons:
/// `publish` installs no tools and is worth keeping that way, and `verify`
/// runs before anything is built, so a broken generator costs nothing.
///
/// **`fetch-depth: 0` is load-bearing.** `actions/checkout` is shallow by
/// default, and a changelog walked over one commit is empty.
#[test]
fn the_release_notes_are_generated_from_conventional_commits() {
    let workflow = read(".github/workflows/release.yml");

    let verify = job(&workflow, "verify");
    assert!(
        verify.contains("fetch-depth: 0"),
        "the verify job checks out shallow, so the changelog would be walked over a single commit and come out empty"
    );
    assert!(
        verify.contains("git-conventional-commits"),
        "nothing generates release notes from the commit history"
    );
    // The changelog block is repo-owned in its own file, beside the synced
    // convention file that carries none. A generator handed only the synced
    // file has no headlines to group the commits under.
    assert!(
        verify.contains(".config/git-conventional-commits.changelog.yaml"),
        "the changelog step no longer reads the repo's changelog block, so the notes lose their sections"
    );

    let publish = job(&workflow, "publish");
    assert!(
        publish.contains("--notes-file"),
        "the release still takes its body from somewhere other than the generated notes"
    );
    assert!(
        !publish.contains("--generate-notes"),
        "the release still asks GitHub to generate notes, which produced 74 characters for v0.1.0"
    );
}

/// The generator is declared where CI installs it.
///
/// `verify` installs the declared tool set for `MISE_ENV=ci`, so the tool has
/// to be in a `mise.ci.toml` of `.config/mise/conf.d/` — the same rule that
/// `dprint` was moved for after the first release attempt failed on a runner
/// that did not have it.
#[test]
fn the_changelog_generator_is_declared_for_ci() {
    assert!(
        ci_tool_declarations().contains("git-conventional-commits"),
        "the changelog generator is in no `.config/mise/conf.d/*/mise.ci.toml`, so `MISE_ENV=ci` will not install it and the release would publish empty notes"
    );
}

/// The tool declarations `MISE_ENV=ci` loads: the `[tools…]` tables of every
/// `.config/mise/conf.d/*/mise.ci.toml`, comment lines dropped. The synced
/// `.config/mise.toml` declares no tools at all.
fn ci_tool_declarations() -> String {
    let mut folders: Vec<PathBuf> = std::fs::read_dir(root().join(".config/mise/conf.d"))
        .expect(".config/mise/conf.d is readable")
        .flatten()
        .map(|e| e.path())
        .collect();
    folders.sort();
    let mut out = String::new();
    for folder in folders {
        let Ok(text) = std::fs::read_to_string(folder.join("mise.ci.toml")) else {
            continue;
        };
        let mut in_tools = false;
        for line in text.lines().map(str::trim) {
            if line.starts_with('[') {
                in_tools = line.starts_with("[tools");
            }
            if in_tools && !line.starts_with('#') {
                out.push_str(line);
                out.push('\n');
            }
        }
    }
    assert!(
        !out.is_empty(),
        "no `[tools]` table in any conf.d/*/mise.ci.toml — this scan is reading the wrong files"
    );
    out
}

/// **The digest lookup is anchored to the whole asset name.**
///
/// `SHA256SUMS` lists the raw binary and the tarball, and the raw name is a
/// strict *prefix* of the tarball's — `claude-status-darwin-arm64` against
/// `claude-status-darwin-arm64.tar.gz`. `shasum` writes the shorter name first,
/// so the obvious `grep "$asset" SHA256SUMS | head -1` hands back the **raw
/// binary's** digest for a `url` that points at the tarball.
///
/// That failure is silent in every direction that matters. The bump job stays
/// green, `brew audit` never fetches the URL, and the formula is well-formed —
/// it just fails the checksum for every user who installs it.
///
/// Measured against the real published manifest, not a guess: v0.1.0's raw
/// binary is `9d088dc5…` and its tarball is `af64e2a6…`.
#[test]
fn the_digest_lookup_is_anchored_to_the_whole_asset_name() {
    let dir = tempfile::TempDir::new().expect("a temp dir");
    // The exact shape `shasum -a 256 *` produces, shorter name first.
    std::fs::write(
        dir.path().join("SHA256SUMS"),
        "9d088dc57367f21870ddb55dba50e7a926ff0b1b5761cae6b0059770019f2f65  claude-status-darwin-arm64\naf64e2a6ed8c0b27d6d9a0473ab5b8c9b7ce1cf123d720f4612c68ae58a9a044  claude-status-darwin-arm64.tar.gz\n",
    )
    .expect("fixture manifest");

    let out = bash(
        r#"
        digest_for SHA256SUMS claude-status-darwin-arm64.tar.gz
        digest_for SHA256SUMS claude-status-darwin-arm64

        # CONTROL: the naive lookup this helper exists to replace. If this does
        # NOT return the raw binary's digest for the tarball's name, the prefix
        # collision has gone away and the assertions above stopped testing it.
        grep "claude-status-darwin-arm64" SHA256SUMS | head -1 | awk '{print $1}'
        "#,
        dir.path(),
    );

    assert!(
        out.status.success(),
        "digest_for failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );

    let got: Vec<&str> = std::str::from_utf8(&out.stdout).expect("utf8").lines().collect();
    assert_eq!(got.len(), 3, "expected three digests, got {got:?}");

    assert_eq!(
        got[0], "af64e2a6ed8c0b27d6d9a0473ab5b8c9b7ce1cf123d720f4612c68ae58a9a044",
        "the tarball's name returned the wrong digest — every `brew install` would fail the checksum"
    );
    assert_eq!(
        got[1], "9d088dc57367f21870ddb55dba50e7a926ff0b1b5761cae6b0059770019f2f65",
        "the raw binary's name returned the wrong digest"
    );
    assert_eq!(
        got[2], got[1],
        "the naive lookup no longer returns the raw binary's digest for the tarball's name, so this test's premise is stale and it is guarding nothing"
    );
    assert_ne!(
        got[0], got[1],
        "the two assets must not share a digest — the fixture is wrong"
    );
}

/// **An asset that is not in the manifest fails loudly, rather than emptily.**
///
/// The lookup is keyed by asset name, so a *wrong* name does not return a wrong
/// digest — it returns nothing. An empty `--sha256` is worse than a wrong one:
/// `brew` falls back to a best-effort download instead of refusing, so the
/// formula ships with no integrity check at all.
///
/// This is the compounding half of the asset-name hazard. Nothing offline
/// catches a wrong name — `brew audit --strict` exits 0 on a URL that 404s,
/// measured — so this guard is the only thing standing between a renamed asset
/// and a formula with an empty digest.
#[test]
fn an_asset_missing_from_the_manifest_fails_instead_of_returning_empty() {
    let dir = tempfile::TempDir::new().expect("a temp dir");
    std::fs::write(
        dir.path().join("SHA256SUMS"),
        "af64e2a6ed8c0b27d6d9a0473ab5b8c9b7ce1cf123d720f4612c68ae58a9a044  claude-status-darwin-arm64.tar.gz\n",
    )
    .expect("fixture manifest");

    let missing = bash(
        "digest_for SHA256SUMS claude-status-aarch64-apple-darwin.tar.gz",
        dir.path(),
    );
    assert!(
        !missing.status.success(),
        "a name absent from the manifest exited 0 — the bump job would commit an empty sha256 and brew would stop verifying anything"
    );
    assert!(
        String::from_utf8_lossy(&missing.stdout).trim().is_empty(),
        "a failed lookup still printed something on stdout, which the caller would capture as a digest"
    );

    // CONTROL: the same helper, same manifest, a name that IS present. Without
    // this, the assertion above passes just as well when `digest_for` is broken
    // for every input.
    let present = bash("digest_for SHA256SUMS claude-status-darwin-arm64.tar.gz", dir.path());
    assert!(
        present.status.success(),
        "the helper failed on a name that is present, so its failure above proves nothing: {}",
        String::from_utf8_lossy(&present.stderr)
    );
}

/// The path of the formula template — the source the tap is generated from.
const TEMPLATE: &str = ".config/homebrew/claude-status.rb";

/// **The render produces a complete formula, substituting exactly two fields.**
///
/// Run against the **real template**, not a fixture, so the thing under test is
/// the file that will actually be published. A fixture would let the template
/// drift into a shape the render cannot handle while this stayed green.
///
/// `version` is deliberately not one of the substituted fields. A `version` line
/// beside a version-bearing url is a hard `brew audit` failure — brew scans the
/// version out of the url — measured this cycle against a scratch tap, where
/// adding one took `brew audit` from exit 0 to exit 1 with "redundant with
/// version scanned from URL".
#[test]
fn the_render_produces_a_whole_formula_with_the_new_url_and_digest() {
    let dir = tempfile::TempDir::new().expect("a temp dir");
    let template = read(TEMPLATE);

    let new_url = "https://github.com/virajp/claude-status/releases/download/v1.0.0/claude-status-darwin-arm64.tar.gz";
    let new_digest = "1111111111111111111111111111111111111111111111111111111111111111";

    // Into a path that does not exist, and two directories deep — the first
    // release creates `Formula/claude-status.rb` in a tap that has no
    // `Formula/` at all, so "the output must already exist" would be a
    // one-time manual seeding step. It is not one.
    let out_rel = "tap/Formula/claude-status.rb";
    let out = bash(
        &format!(
            "render_formula {}/{TEMPLATE} '{new_url}' '{new_digest}' {out_rel}",
            root().display()
        ),
        dir.path(),
    );
    assert!(
        out.status.success(),
        "render_formula failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );

    let after = std::fs::read_to_string(dir.path().join(out_rel)).expect("the rendered formula");

    assert!(after.contains(new_url), "the new url is not in the rendered formula");
    assert!(
        after.contains(new_digest),
        "the new digest is not in the rendered formula"
    );
    assert!(
        !after.contains("releases/download/v0.1.0/"),
        "the template's own url survived the render — the tap would serve the previous release under the new version's name"
    );
    assert!(
        !after.contains("af64e2a6"),
        "the template's own digest survived the render — brew would fail the checksum on the new tarball"
    );

    // A `version` line is never introduced. Nothing adds one today; this pins
    // that, because the failure is invisible until `brew audit` runs.
    assert!(
        !after.lines().any(|l| l.trim_start().starts_with("version ")),
        "the render introduced a `version` line, which is a hard `brew audit` failure beside a version-bearing url"
    );

    // The whole formula is present, not just the two fields. These are exactly
    // the parts that would live only in the tap under a patch-in-place scheme,
    // where nothing in this repo could see them drift.
    for kept in [
        "desc \"Status line for Claude Code\"",
        "homepage \"https://claude-status.virajp.dev\"",
        "license \"MIT\"",
        "depends_on arch: :arm64",
        "depends_on :macos",
        "bin.install \"claude-status\"",
        "def caveats",
        "--configure",
        "OVERWRITES",
        "strategy :github_latest",
    ] {
        assert!(after.contains(kept), "the rendered formula is missing `{kept}`");
    }

    // The `livecheck` block carries a `url` line of its own. Only the top-level
    // one is the tarball; overwriting the nested one would point livecheck at
    // the archive instead of at the formula's stable url.
    assert!(
        after.contains("    url :stable"),
        "the render overwrote the `livecheck` block's `url :stable` with the tarball url"
    );

    assert_eq!(
        after.lines().count(),
        template.lines().count(),
        "the render changed the line count, so it did more than substitute two values"
    );
}

/// **A template the render cannot place stops the bump.**
///
/// `awk` exits 0 whether or not a pattern ever matched, so a template that
/// changed shape would sail through a render that silently emitted the
/// template's own url and digest — publishing the previous release's bytes
/// under the new version's name, with the run green. That is the quiet failure
/// this job was always most likely to have.
#[test]
fn the_render_refuses_a_template_it_cannot_place() {
    let dir = tempfile::TempDir::new().expect("a temp dir");
    let url = "https://example.com/x.tar.gz";
    let digest = "2222222222222222222222222222222222222222222222222222222222222222";

    // No `url` line at all — nothing to substitute.
    std::fs::write(
        dir.path().join("no-url.rb"),
        "class ClaudeStatus < Formula\n  sha256 \"abc\"\nend\n",
    )
    .expect("fixture");
    let no_url = bash(
        &format!("render_formula no-url.rb '{url}' '{digest}' out.rb"),
        dir.path(),
    );
    assert!(
        !no_url.status.success(),
        "a template with no `url` line rendered successfully — the bump would report success having published the wrong bytes"
    );

    // Two `url` lines — the substitution would be ambiguous.
    std::fs::write(
        dir.path().join("two-urls.rb"),
        "class ClaudeStatus < Formula\n  url \"a\"\n  url \"b\"\n  sha256 \"abc\"\nend\n",
    )
    .expect("fixture");
    let two_urls = bash(
        &format!("render_formula two-urls.rb '{url}' '{digest}' out.rb"),
        dir.path(),
    );
    assert!(
        !two_urls.status.success(),
        "a template with two `url` lines was accepted — the render cannot know which one the tarball is"
    );

    // CONTROL: the real template must succeed with the same helper and the same
    // arguments. Without it, both assertions above pass just as well when
    // `render_formula` rejects everything it is given.
    let good = bash(
        &format!(
            "render_formula {}/{TEMPLATE} '{url}' '{digest}' out.rb",
            root().display()
        ),
        dir.path(),
    );
    assert!(
        good.status.success(),
        "the helper rejected the shipped template, so its refusals above prove nothing: {}",
        String::from_utf8_lossy(&good.stderr)
    );
}

/// A formula rendered from the real template, in a scratch tap, for the
/// metadata tests below. Returns the tap directory and the rendered file's
/// sha256 as `shasum` reports it.
fn rendered_tap(dir: &std::path::Path, url: &str, digest: &str) -> (PathBuf, String) {
    let tap = dir.join("tap");
    let out = bash(
        &format!(
            "render_formula {}/{TEMPLATE} '{url}' '{digest}' tap/Formula/claude-status.rb",
            root().display()
        ),
        dir,
    );
    assert!(
        out.status.success(),
        "render_formula failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    let sum = bash("shasum -a 256 tap/Formula/claude-status.rb | awk '{ print $1 }'", dir);
    let formula_digest = String::from_utf8_lossy(&sum.stdout).trim().to_string();
    assert_eq!(
        formula_digest.len(),
        64,
        "shasum did not yield a digest: {formula_digest:?}"
    );
    (tap, formula_digest)
}

/// **The metadata is what mise reads, field for field.**
///
/// mise resolves `brew:virajp/tap/claude-status` from
/// `api/formula/claude-status.json` at the tap's `HEAD` before it ever looks at
/// the formula, and then fetches the formula at `tap_git_head`, verifies it
/// against `ruby_source_checksum`, and runs its `install`. Every field asserted
/// here is one mise refuses to install without, or one it writes into the keg's
/// receipt and reads back on upgrade (`tap`).
///
/// Measured against mise 2026.9.5: without this file, resolution falls back to
/// mise's Ruby shim, which fails on this formula with "could not infer formula
/// version" — it reads the version from the url's basename, where there is
/// none. Adding the `version` line it asks for is the `brew audit` failure
/// `the_render_produces_a_whole_formula_with_the_new_url_and_digest` pins.
#[test]
fn the_metadata_render_describes_the_formula_at_a_pinned_commit() {
    let dir = tempfile::TempDir::new().expect("a temp dir");
    let url = "https://github.com/virajp/claude-status/releases/download/v1.2.3/claude-status-darwin-arm64.tar.gz";
    let digest = "3333333333333333333333333333333333333333333333333333333333333333";
    let commit = "0123456789abcdef0123456789abcdef01234567";
    let (tap, formula_digest) = rendered_tap(dir.path(), url, digest);

    let out = bash(
        &format!("render_formula_api virajp/tap tap Formula/claude-status.rb 1.2.3 '{url}' '{digest}' {commit}"),
        dir.path(),
    );
    assert!(
        out.status.success(),
        "render_formula_api failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );

    let raw = std::fs::read_to_string(tap.join("api/formula/claude-status.json")).expect("the rendered metadata");
    let json: serde_json::Value = serde_json::from_str(&raw).expect("the metadata is JSON");

    assert_eq!(json["name"], "claude-status");
    assert_eq!(
        json["tap"], "virajp/tap",
        "without `tap`, mise records the keg as homebrew/core's and never upgrades it"
    );
    assert_eq!(json["versions"]["stable"], "1.2.3");
    assert_eq!(json["urls"]["stable"]["url"], url);
    assert_eq!(json["urls"]["stable"]["checksum"], digest);
    assert_eq!(json["ruby_source_path"], "Formula/claude-status.rb");
    assert_eq!(
        json["ruby_source_checksum"]["sha256"], formula_digest,
        "the formula checksum is not the rendered formula's — mise would refuse the file it fetches"
    );
    assert_eq!(json["tap_git_head"], commit);
    assert_eq!(
        json["dependencies"],
        serde_json::json!([]),
        "a dependency here is a homebrew/core formula mise will try to fetch; `depends_on :macos` must not become one"
    );
    assert_eq!(
        json["bottle"],
        serde_json::json!({}),
        "a bottle entry sends mise to pour rather than run `install`"
    );
}

/// **Metadata that mise could not act on is not written.**
///
/// Each refusal is a field mise checks before it installs anything. A blank
/// version or a short commit would render as valid JSON and fail only on a
/// user's machine, in `mise bootstrap packages apply`.
#[test]
fn the_metadata_render_refuses_what_mise_would() {
    let dir = tempfile::TempDir::new().expect("a temp dir");
    let url = "https://example.com/x.tar.gz";
    let digest = "4444444444444444444444444444444444444444444444444444444444444444";
    let commit = "89abcdef0123456789abcdef0123456789abcdef";
    let (tap, _) = rendered_tap(dir.path(), url, digest);

    let attempt = |args: &str| {
        bash(
            &format!("render_formula_api virajp/tap tap Formula/claude-status.rb {args}"),
            dir.path(),
        )
    };

    let blank_version = attempt(&format!("'' '{url}' '{digest}' {commit}"));
    assert!(!blank_version.status.success(), "an empty version was accepted");

    let short_commit = attempt(&format!("1.0.0 '{url}' '{digest}' 89abcdef"));
    assert!(
        !short_commit.status.success(),
        "an abbreviated commit was accepted; mise fetches the formula at that exact path"
    );

    let not_a_sha = attempt(&format!("1.0.0 '{url}' '{digest}' HEAD"));
    assert!(
        !not_a_sha.status.success(),
        "`HEAD` was accepted as a commit; it is the drift the pin exists to prevent"
    );

    let no_formula = bash(
        &format!("render_formula_api virajp/tap tap Formula/missing.rb 1.0.0 '{url}' '{digest}' {commit}"),
        dir.path(),
    );
    assert!(
        !no_formula.status.success(),
        "metadata was rendered for a formula that does not exist"
    );
    assert!(
        !tap.join("api/formula/missing.json").exists(),
        "and a file was written for it"
    );

    // CONTROL: the same arguments, well-formed, succeed.
    let good = attempt(&format!("1.0.0 '{url}' '{digest}' {commit}"));
    assert!(
        good.status.success(),
        "the helper rejected well-formed arguments, so its refusals above prove nothing: {}",
        String::from_utf8_lossy(&good.stderr)
    );
}

/// **The bump job commits the formula before its metadata, and pushes both.**
///
/// `tap_git_head` must name a commit that contains the formula it describes,
/// and a commit's sha does not exist until it is made — so the order in the
/// job is the correctness, not tidiness. The metadata is rendered from
/// `git rev-parse HEAD` taken after the formula commit, and it is rendered
/// regardless of whether the formula changed, because every release before the
/// metadata existed left a tap whose formula is current and whose metadata is
/// absent.
#[test]
fn the_bump_job_renders_metadata_after_committing_the_formula() {
    let workflow = read(".github/workflows/release.yml");
    let (_, jobs) = split_jobs(&workflow);
    let bump = jobs
        .iter()
        .find(|(n, _)| *n == "bump-tap")
        .map(|(_, b)| b.as_str())
        .expect("release.yml lost its `bump-tap` job");

    let formula_commit = bump
        .find("git commit -m \"claude-status $VERSION\"")
        .expect("the formula commit is gone");
    let metadata = bump
        .find("render_formula_api")
        .expect("bump-tap no longer renders the api metadata");
    let metadata_add = bump
        .find("git add api/formula/claude-status.json")
        .expect("the metadata is never staged");
    let push = bump.rfind("git push").expect("bump-tap never pushes");

    assert!(
        formula_commit < metadata,
        "the metadata is rendered before the formula is committed, so it pins a commit without the formula"
    );
    // The sha is read inside the render call, after the formula commit — not
    // from a variable captured earlier, which would be the pre-bump `HEAD`.
    let call = &bump[metadata..metadata_add];
    assert!(
        call.contains("$(git rev-parse HEAD)"),
        "the metadata is not pinned to the post-commit `git rev-parse HEAD`:\n{call}"
    );
    assert!(metadata_add < push, "the metadata is staged after the push");

    // Not inside the formula's "nothing changed" branch: an early `exit 0`
    // between the formula check and the metadata render would skip the render
    // on exactly the tap this change has to repair.
    let between = &bump[formula_commit..metadata];
    assert!(
        !between.contains("exit 0"),
        "an `exit 0` sits between the formula commit and the metadata render:\n{between}"
    );
}

/// **Each `L` helper finds `local.py` from any folder.**
///
/// `bump-tap` runs `cd tap` and then calls `L render_formula_api`. With a
/// relative path to `local.py`, that call failed, and the v1.3.1 release
/// pushed no formula to the tap. The path must start at `$GITHUB_WORKSPACE`.
#[test]
fn every_release_helper_calls_local_py_by_an_absolute_path() {
    let workflow = read(".github/workflows/release.yml");
    let helpers: Vec<&str> = workflow
        .lines()
        .filter(|l| l.trim_start().starts_with("L() {"))
        .collect();
    assert!(!helpers.is_empty(), "release.yml defines no `L` helper");
    for line in helpers {
        assert!(
            line.contains("\"$GITHUB_WORKSPACE/.config/mise/tasks/_scripts/local.py\""),
            "an `L` helper calls local.py by a relative path, which breaks after a `cd`:\n{line}"
        );
    }
}

/// **The shipped template is a formula, not a stub.**
///
/// It is the only copy of `desc`, `homepage`, `caveats` and the `depends_on`
/// pair — the tap's file is generated from it — so anything missing here is
/// missing from what users install, and no `brew` gate in CI would say so.
#[test]
fn the_formula_template_carries_the_whole_contract() {
    let raw = read(TEMPLATE);

    // **Comments stripped before anything is scanned.** The template explains
    // its own `depends_on` ordering in the comment directly above it, and that
    // prose names `depends_on :macos` *before* the real `depends_on arch:`
    // line — so the ordering check below read the comment and failed against a
    // correctly ordered file. This repo has now had four guards match their own
    // explanatory prose; stripping is not optional here.
    let template: String = raw
        .lines()
        .filter(|l| !l.trim_start().starts_with('#'))
        .collect::<Vec<_>>()
        .join("\n");

    // The refusal criterion 4 asks for, and the order `brew style` enforces.
    let arch = template.find("depends_on arch: :arm64").expect("no arm64 requirement");
    let macos = template.find("depends_on :macos").expect("no macos requirement");
    assert!(
        arch < macos,
        "`depends_on :macos` precedes `depends_on arch:`; `FormulaAudit/DependencyOrder` fails on that ordering"
    );

    // Criterion 2: the caveats name the command and warn about the overwrite.
    let caveats = template
        .split("def caveats")
        .nth(1)
        .and_then(|s| s.split("EOS\n    end").next())
        .expect("no caveats block");
    assert!(
        caveats.contains("--configure"),
        "the caveats do not name `claude-status --configure`"
    );
    assert!(
        caveats.contains("OVERWRITES") || caveats.to_lowercase().contains("overwrites"),
        "the caveats do not warn that --configure overwrites an existing status line"
    );
    assert!(
        caveats.contains("https://"),
        "the caveats give no website url, so criterion 2 is unmet"
    );

    // **This guard was inverted, and the inversion is the point.** It used to
    // forbid `claude-status.virajp.dev` because the DNS record did not exist,
    // so shipping it would have been a dead link in the first thing a user
    // reads. The record exists now — the domain serves, and it is what
    // `--help`, the readme and the site itself all name.
    //
    // What survived the fix is the *interim*: `claude-status-site.pages.dev`
    // still resolves, so nothing breaks, and a formula naming it is a second
    // address for the same pages with nothing pointing anyone at it. Two
    // addresses is how one of them stops being maintained without anybody
    // noticing.
    assert!(
        !template.contains("pages.dev"),
        "the template names the `pages.dev` interim; the vanity domain resolves now and is what \
         `--help` and the readme give — one address, or neither stays current"
    );
    assert!(
        template.contains("https://claude-status.virajp.dev"),
        "the template no longer names the site at all"
    );

    assert!(
        !template.lines().any(|l| l.trim_start().starts_with("version ")),
        "the template carries a `version` line beside a version-bearing url, which is a hard `brew audit` failure"
    );

    // **The newest version is the latest GitHub release, never the newest tag.**
    // Without a `livecheck` block brew falls back to its `Git` strategy, which
    // reads every tag — and `site-v9` scans as version `9`, above `1.3.0`. The
    // tap's autobump then asked for `releases/download/v9/…` and got a 404
    // every day from 2026-08-27 to 2026-10-17.
    let livecheck = template
        .split("livecheck do")
        .nth(1)
        .and_then(|s| s.split("\n  end").next())
        .expect("no livecheck block");
    assert!(
        livecheck.contains("strategy :github_latest"),
        "the livecheck block does not read the latest GitHub release, so a `site-v*` tag can pass for a release"
    );
    assert!(
        livecheck.contains("url :stable"),
        "the livecheck block has no `url`, which brew requires in every livecheck block"
    );
}

/// **The bump job never spells an asset name — it reads the published release.**
///
/// A formula whose `url` names an asset that does not exist is clean at every
/// gate that exists. Plain `brew audit` does not fetch the URL, and
/// `brew audit --strict` was measured this cycle exiting 0 against a URL
/// returning 404. `brew bump-formula-pr` treats the url as an opaque string
/// too. So a mistyped or drifted asset name surfaces first as a failed
/// `brew install`, after the tag is cut, in front of the first user — with no
/// CI signal anywhere behind it.
///
/// The fix is structural rather than another assertion: if the job takes both
/// the name and the url from what GitHub actually published, there is no name
/// to get wrong. This guard pins that it keeps doing so.
///
/// Note `job()` strips comments before matching. The prose above and in the
/// workflow names every construct being banned, so a scan that read comments
/// would pass on the comment alone.
#[test]
fn the_bump_job_takes_the_asset_from_the_published_release() {
    let workflow = read(".github/workflows/release.yml");
    let bump = job(&workflow, "bump-tap");

    assert!(
        bump.contains("gh release view"),
        "the bump job does not query the release, so it must be reconstructing the asset name locally"
    );
    assert!(
        bump.contains(".assets[]"),
        "the bump job does not read the release's asset list"
    );

    // The two shapes that would mean a name was written down rather than read.
    assert!(
        !bump.contains("releases/download"),
        "the bump job builds a download URL itself; it must use the `url` the release reports, which cannot 404"
    );
    assert!(
        !bump.contains("claude-status-"),
        "the bump job spells an asset name literally; nothing offline catches a wrong one, so it must come from the published release"
    );

    // The digest and the rewrite go through the tested helpers rather than
    // being re-implemented in YAML, where no test could reach them.
    assert!(
        bump.contains("digest_for"),
        "the bump job does not use `digest_for`, so its digest lookup is unanchored and untested"
    );
    assert!(
        bump.contains("render_formula"),
        "the bump job does not use `render_formula`, so its render is untested"
    );
    assert!(
        bump.contains(".config/homebrew/claude-status.rb"),
        "the bump job does not render from this repo's template, so the tap's formula would be authoritative and free to drift"
    );

    // Ordering is load-bearing: reading a release that does not exist yet
    // cannot give ground truth.
    let header = bump.lines().take(4).collect::<String>();
    assert!(
        header.contains("publish"),
        "the bump job does not declare `needs: publish`, so it could run before the release it reads from exists"
    );
}

/// **Pushing to the tap uses a minted App token, not a credential at rest.**
///
/// `GITHUB_TOKEN` cannot reach another repository, so this job needs a
/// credential of its own — and the three candidates differ entirely in what is
/// sitting in this repository's secrets between releases. A PAT is
/// account-level and can reach every repo the account can. A deploy key is
/// scoped to the tap but can push to it forever. A GitHub App leaves nothing at
/// rest that can push anything: the secrets authorise *minting*, and the token
/// is installation-scoped, short-lived, and revoked when the job ends.
///
/// This guard pins the choice rather than the reasoning, because the two
/// rejected options are each one line away and both would work.
#[test]
fn the_tap_push_uses_a_minted_app_token() {
    let workflow = read(".github/workflows/release.yml");
    let bump = job(&workflow, "bump-tap");

    assert!(
        bump.contains("actions/create-github-app-token"),
        "the tap credential is not a minted App token"
    );
    assert!(
        bump.contains("steps.tap-token.outputs.token"),
        "the tap checkout does not use the minted token, so minting it achieved nothing"
    );
    assert!(
        bump.contains("permission-contents: write"),
        "the minted token does not narrow its permissions, so it carries whatever the installation was granted"
    );

    // `app-id` is deprecated in favour of `client-id`. The secret name is the
    // same either way, so nothing else would catch a silent swap back.
    assert!(
        bump.contains("client-id:"),
        "the App is identified by the deprecated `app-id` input rather than `client-id`"
    );

    // The two rejected credentials, neither of which may creep back.
    assert!(
        !bump.contains("ssh-key:"),
        "the tap checkout uses a deploy key — a long-lived private key that can push to the tap forever"
    );

    // Every secret this job touches, by name. Substring-matching for "pat"
    // does not work here and the first draft of this test proved it: `path:
    // tap` contains it. Enumerating the references is exact, and it also
    // catches a credential nobody thought to ban.
    let secrets: Vec<&str> = bump
        .match_indices("secrets.")
        .map(|(i, _)| {
            let rest = &bump[i + "secrets.".len()..];
            let end = rest
                .find(|c: char| !c.is_ascii_alphanumeric() && c != '_')
                .unwrap_or(rest.len());
            &rest[..end]
        })
        .collect();

    assert!(
        !secrets.is_empty(),
        "the bump job references no secrets at all — it cannot be authenticating to another repository, so this test is reading the wrong job"
    );
    for name in &secrets {
        assert!(
            matches!(*name, "APP_ID" | "APP_KEY"),
            "the bump job uses `secrets.{name}`; the only credentials it may hold are the App's client id and private key, which mint a short-lived scoped token rather than being able to push themselves"
        );
    }
}

/// Splits a workflow into everything before `jobs:` and each job under it.
///
/// A job opens at exactly two spaces of indent and runs to the next line at
/// that indent, or EOF. The same shape `tests/site.rs` uses, and duplicated
/// rather than shared because each `tests/*.rs` is its own crate.
fn split_jobs(workflow: &str) -> (String, Vec<(&str, String)>) {
    let jobs_at = workflow.find("\njobs:").expect("release.yml has no `jobs:` block");
    let preamble = workflow[..jobs_at].to_string();

    let mut jobs: Vec<(&str, String)> = Vec::new();
    let mut current: Option<(&str, Vec<&str>)> = None;
    for line in workflow[jobs_at..].lines() {
        let is_header = line.starts_with("  ")
            && !line.starts_with("   ")
            && line.trim_end().ends_with(':')
            && !line.trim_start().starts_with('#');
        if is_header {
            if let Some((name, body)) = current.take() {
                jobs.push((name, body.join("\n")));
            }
            current = Some((line.trim().trim_end_matches(':'), vec![line]));
        } else if let Some((_, body)) = current.as_mut() {
            body.push(line);
        }
    }
    if let Some((name, body)) = current.take() {
        jobs.push((name, body.join("\n")));
    }
    (preamble, jobs)
}

/// **The tap credential is reachable from exactly one job.**
///
/// `site.yml` has had a containment test since it gained a deploy secret;
/// `release.yml` had none, because until this cycle it had no secret worth
/// containing. It does now.
///
/// The threat is not a pull request — this workflow does not run on one. It is
/// that `verify`, `test`, `build` and `publish` all run `cargo`, and a cargo
/// build executes **build scripts from every dependency in the tree**. A
/// credential in one of those jobs' environments is a credential offered to
/// arbitrary third-party code on every release. `bump-tap` compiles nothing, so
/// keeping the App there is what makes the supply-chain surface not overlap the
/// credential surface.
///
/// Asserted for every job that is not `bump-tap` rather than for the four by
/// name, so adding a fifth cannot quietly open a path.
#[test]
fn only_the_bump_job_can_reach_the_tap_credential() {
    let workflow = read(".github/workflows/release.yml");
    let (preamble, jobs) = split_jobs(&workflow);

    // A workflow-level `env:` sits above `jobs:` and reaches every job in the
    // file, so a secret there defeats every per-job assertion below.
    assert!(
        !preamble.contains("secrets."),
        "a secret is referenced above `jobs:`; a workflow-level `env` reaches every job, including the ones that run cargo:\n{preamble}"
    );

    let names: Vec<&str> = jobs.iter().map(|(n, _)| *n).collect();
    assert!(
        names.contains(&"bump-tap"),
        "release.yml lost its `bump-tap` job; found {names:?}"
    );
    assert!(
        names.contains(&"publish"),
        "release.yml lost its `publish` job; found {names:?}"
    );

    for (name, body) in &jobs {
        if *name == "bump-tap" {
            continue;
        }
        assert!(
            !body.contains("secrets."),
            "job `{name}` names a secret. Only `bump-tap` may, because it is the only job that does not run cargo — every other job executes dependency build scripts:\n{body}"
        );
    }

    // Every `secrets.` in the file is inside `bump-tap`, wherever it was
    // written. Counting closes the gap the per-job loop leaves if a reference
    // ends up somewhere `split_jobs` does not attribute to a job at all.
    let bump = jobs
        .iter()
        .find(|(n, _)| *n == "bump-tap")
        .map(|(_, b)| b.as_str())
        .expect("checked above");
    assert_eq!(
        workflow.matches("secrets.").count(),
        bump.matches("secrets.").count(),
        "a `secrets.` reference lives outside the `bump-tap` job"
    );
}
