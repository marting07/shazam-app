"""Check exact Git snapshots before publishing, without reading ignored audio."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

# These three demo blobs already ship with the original repository.
DEMOS = {
    "music_db/song_a.wav": "46a023fde8f2ea272b66977793086f1a19e07e2e",
    "music_db/song_b.wav": "a3aae7d4d3eb034ddca75ce12b5e5273977551df",
    "music_db/song_c.wav": "626cea7b644e8cc51be7a5aff65139c659684195",
}
PUBLIC = re.compile(
    r"(?:[\w-]+\.(?:py|md)|requirements(?:-lab)?\.txt|\.gitignore|"
    r"\.github/workflows/ci\.yml|"
    r"\.githooks/pre-(?:commit|push)|docs/(?:[\w-]+\.md|constellations\.template\.html|lab\.(?:html|css|js)|lab-mic\.js)|"
    r"scripts/[\w-]+\.(?:py|sh)|tests/[\w-]+\.py)"
)
LOCAL_PATH = re.compile(r"(?:/(?:Users|home)/[^/\s]+/|[A-Za-z]:[\\/]Users[\\/])")
MAX_BYTES = 512 * 1024
GITHUB_TOKEN = re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})")


def git(*args):
    return subprocess.check_output(["git", *args])


def entries(commit):
    if commit:
        records = git("ls-tree", "-rz", commit)
    else:
        records = git("ls-files", "--stage", "-z")
    for record in records.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        mode, second, third = meta.decode().split()
        if not commit and third != "0":
            raise ValueError("Unresolved merge in index")
        yield os.fsdecode(path), mode, third if commit else second


def public_text(path, mode, oid):
    if mode not in ("100644", "100755"):
        raise ValueError("Only regular files are allowed")
    if DEMOS.get(path) == oid:
        return None
    if not PUBLIC.fullmatch(path) or path.casefold().startswith(("secrets.", "credentials.")):
        raise ValueError("Path outside the reviewed publication list")
    if int(git("cat-file", "-s", oid)) > MAX_BYTES:
        raise ValueError("File above 512 KiB")
    text = git("cat-file", "blob", oid).decode("utf-8")
    if "\0" in text or LOCAL_PATH.search(text):
        raise ValueError("Binary content or local user path")
    if GITHUB_TOKEN.search(text):
        raise ValueError("Possible GitHub token")
    if path == "docs/lab.html" and ('id="trace"' in text or '<script src="/lab.js" defer></script>' not in text):
        raise ValueError("Expected the interactive lab shell without a generated trace")
    if path == "docs/constellations.template.html":
        trace = '<script type="application/json" id="trace">__TRACE__</script>'
        if text.count(trace) != 1 or text.count('id="trace"') != 1:
            raise ValueError("Expected an empty viewer template, not a generated trace")
    return text


def scan(commit=None):
    scanner = Path(".venv/bin/gitleaks").resolve()
    if not scanner.is_file():
        scanner = shutil.which("gitleaks")
    if not scanner:
        raise ValueError("Install Gitleaks 8.30.1 or later to run the checks")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, mode, oid in entries(commit):
            try:
                text = public_text(path, mode, oid)
            except ValueError as error:
                raise ValueError(f"{path!r}: {error}") from error
            if text is not None:
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
        if commit:
            message = git("show", "-s", "--format=%B", commit)
            if LOCAL_PATH.search(message.decode("utf-8")) or GITHUB_TOKEN.search(message.decode("utf-8")):
                raise ValueError("Local user path or possible token in commit message")
            (root / "commit-message.txt").write_bytes(message)
        subprocess.run([scanner, "dir", "--redact", "--no-banner",
                        "--ignore-gitleaks-allow", "."], cwd=root, check=True)


def outgoing(remote, lines):
    seen = set()
    for line in lines:
        _, local, destination, old = line.split()
        if destination == "refs/heads/main":
            raise ValueError("Push a review branch and open a pull request for main")
        if not destination.startswith("refs/heads/"):
            raise ValueError("Only branch pushes are covered by this policy")
        if not local.strip("0"):
            continue
        # On a new branch, skip history already present on this remote.
        exclusions = [f"^{old}"] if old.strip("0") else ["--not", f"--remotes={remote}"]
        for oid in git("rev-list", local, *exclusions).decode().splitlines():
            if oid not in seen:
                seen.add(oid)
                yield oid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("staged", "push"))
    parser.add_argument("remote", nargs="?")
    args = parser.parse_args()
    if args.mode == "staged":
        scan()
    else:
        for commit in outgoing(args.remote, sys.stdin):
            print(f"Checking {commit[:12]}", flush=True)
            scan(commit)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Publication blocked: {error}")
