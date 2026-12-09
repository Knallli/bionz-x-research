"""ILCE-6700 input identities: read ``tools/research/a6700_inputs.toml`` and check the local copies.

The manifest is the single place the a6700 tools read input identity from (names, sizes,
SHA-256; the proprietary files themselves are never committed). A missing or different input
yields one exact message: which input, where it goes, its expected identity and where to get it
(docs/REPRODUCE_A6700.md).

    python -m tools.research.a6700_inputs              # presence + size of every input (fast)
    python -m tools.research.a6700_inputs --verify     # also SHA-256 (cached per host by size+mtime)
    python -m tools.research.a6700_inputs --json

Python rather than Rust: this is a manifest reader over ``hashlib`` (C speed) whose callers are
Python ``ensure_ready()`` functions; there is no hot loop to port.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib
except ImportError:  # pragma: no cover - Python < 3.11
    import tomli as tomllib  # type: ignore

from project_paths import PROJECT_ROOT, host_state_dir

MANIFEST_REL = Path("tools") / "research" / "a6700_inputs.toml"
GUIDE = "docs/REPRODUCE_A6700.md"
HASH_CACHE_NAME = "a6700-input-hashes.json"


class InputError(RuntimeError):
    """One or more inputs are missing or differ; the message names each with the fix."""


@dataclass
class Status:
    name: str
    group: str
    path: str
    state: str          # ok | missing | size | sha | unverified
    detail: str = ""
    bootstrap: bool = True

    @property
    def ok(self) -> bool:
        return self.state in ("ok", "unverified")


def load(root: Path = PROJECT_ROOT) -> dict:
    with (Path(root) / MANIFEST_REL).open("rb") as handle:
        return tomllib.load(handle)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_sha256(directory: Path, pattern: str) -> tuple[str, int]:
    digest = hashlib.sha256()
    files = sorted(Path(directory).glob(pattern), key=lambda p: p.name)
    for path in files:
        digest.update(path.read_bytes())
    return digest.hexdigest(), len(files)


class HashCache:
    """SHA-256 per (path, size, mtime_ns), kept per host so a 4 GiB image is hashed once."""

    def __init__(self, path: Path | None):
        self.path = path
        self.data: dict = {}
        if path and path.is_file():
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                self.data = {}

    def sha(self, path: Path) -> str:
        st = path.stat()
        key = f"{path.as_posix()}|{st.st_size}|{st.st_mtime_ns}"
        if key not in self.data:
            self.data[key] = sha256_file(path)
            if self.path:
                self.path.write_text(json.dumps(self.data, indent=1, sort_keys=True), encoding="utf-8")
        return self.data[key]


def missing_message(name: str, spec: dict, manifest: dict) -> str:
    kind = spec.get("kind", "file")
    if kind == "tree":
        ident = f"{spec['count']} {spec['glob']} files, tree sha256 {spec['tree_sha256']}"
    elif kind == "dir":
        ident = "directory" + (f", extracted from input {spec['derived_from']}" if spec.get("derived_from") else "")
    else:
        ident = f"{spec['size']} bytes, sha256 {spec['sha256']}"
    return (f"input {name} (group {spec.get('group', '?')}) missing: put it at {spec['path']} ({ident}); "
            f"{spec.get('origin', '')}. See {GUIDE}.")


def check_one(name: str, spec: dict, root: Path, verify: bool, cache: HashCache, manifest: dict) -> Status:
    path = Path(root) / spec["path"]
    kind = spec.get("kind", "file")
    st = Status(name, spec.get("group", "?"), spec["path"], "ok", bootstrap=bool(spec.get("bootstrap", True)))
    if kind in ("dir", "tree"):
        if not path.is_dir():
            st.state, st.detail = "missing", missing_message(name, spec, manifest)
            return st
        if kind == "tree":
            sha, count = tree_sha256(path, spec["glob"])
            if sha != spec["tree_sha256"] or count != spec["count"]:
                st.state = "sha"
                st.detail = (f"input {name}: {spec['path']} has {count} {spec['glob']} files, tree sha256 {sha}; "
                             f"expected {spec['count']} files, {spec['tree_sha256']} (wrong firmware version?)")
        return st
    if not path.is_file():
        st.state, st.detail = "missing", missing_message(name, spec, manifest)
        return st
    size = path.stat().st_size
    if size != spec["size"]:
        st.state = "size"
        st.detail = (f"input {name}: {spec['path']} is {size} bytes, expected {spec['size']} "
                     f"(sha256 {spec['sha256']}); replace it with the {manifest.get('firmware', '')} file")
        return st
    if not verify:
        st.state = "unverified"
        return st
    sha = cache.sha(path)
    if sha != spec["sha256"]:
        st.state = "sha"
        st.detail = f"input {name}: {spec['path']} sha256 {sha}, expected {spec['sha256']}"
    return st


def check(names=None, *, root: Path = PROJECT_ROOT, verify: bool = False, manifest: dict | None = None,
          cache_path: Path | None = None) -> list[Status]:
    manifest = manifest or load(root)
    inputs = manifest["input"]
    if cache_path is None and verify:
        cache_path = host_state_dir(root) / HASH_CACHE_NAME
    cache = HashCache(cache_path)
    selected = list(inputs) if names is None else list(names)
    return [check_one(n, inputs[n], Path(root), verify, cache, manifest) for n in selected]


def require(names, *, root: Path = PROJECT_ROOT, verify: bool = False, manifest: dict | None = None) -> None:
    """Raise InputError naming every missing or different input among ``names``."""
    bad = [s for s in check(names, root=root, verify=verify, manifest=manifest) if not s.ok]
    if bad:
        raise InputError("\n".join(s.detail for s in bad))


def path_of(name: str, root: Path = PROJECT_ROOT, manifest: dict | None = None) -> Path:
    manifest = manifest or load(root)
    return Path(root) / manifest["input"][name]["path"]


def ensure_ready(*, root: Path = PROJECT_ROOT, verify: bool = False) -> list[Status]:
    """Bootstrap hook: check every ``bootstrap = true`` input; raise InputError listing the missing ones."""
    manifest = load(root)
    names = [n for n, s in manifest["input"].items() if s.get("bootstrap", True)]
    statuses = check(names, root=root, verify=verify, manifest=manifest)
    bad = [s for s in statuses if not s.ok]
    if bad:
        raise InputError("\n".join(s.detail for s in bad))
    return statuses


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--verify", action="store_true", help="also compare SHA-256 (cached per host)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("names", nargs="*", help="inputs to check (default: all)")
    args = ap.parse_args(argv)
    statuses = check(args.names or None, verify=args.verify)
    if args.json:
        print(json.dumps([s.__dict__ for s in statuses], indent=1))
    else:
        for s in statuses:
            flag = "PASS" if s.ok else ("FAIL" if s.bootstrap else "WARN")
            print(f"{flag:4} {s.group} {s.name:<15} {s.state:<10} {s.path}")
            if s.detail:
                print(f"     {s.detail}")
    return 0 if all(s.ok or not s.bootstrap for s in statuses) else 1


if __name__ == "__main__":
    sys.exit(main())
