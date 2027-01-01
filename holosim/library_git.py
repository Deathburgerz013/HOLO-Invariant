"""Read-only Library reconstruction from explicitly selected Git objects."""

import hashlib
import os
import re
import subprocess

from holosim.canonical import stable_hash
from holosim.library import (
    AUTHORITY, MAX_DOCUMENTS, MAX_SOURCE_BYTES, MAX_TOTAL_BYTES,
    LibraryError, _same, _valid_path, build_library, retrieve_library,
)


def _git(repository, *args):
    env = {key:value for key,value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    try:
        result = subprocess.run(["git","--no-replace-objects","--literal-pathspecs","-C",os.fspath(repository),*args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=15, check=True)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as exc:
        raise LibraryError("Local Git object observation failed.") from exc
    return result.stdout


def _object_identity(raw, oid):
    header = f"blob {len(raw)}\x00".encode("ascii")
    algorithm = "sha1" if len(oid) == 40 else "sha256"
    return hashlib.new(algorithm,header+raw).hexdigest() == oid


def _committed_snapshot(repository, commit, paths):
    if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}",commit):
        raise LibraryError("Expected a full lowercase commit identity.")
    if type(paths) is not list or not 1 <= len(paths) <= MAX_DOCUMENTS:
        raise LibraryError("Expected an explicitly bounded path list.")
    if not all(_valid_path(path) for path in paths) or len(set(paths)) != len(paths):
        raise LibraryError("Invalid or duplicate source path.")
    paths = sorted(paths)
    if _git(repository,"rev-parse","--verify",commit).strip() != commit.encode("ascii") or _git(repository,"cat-file","-t",commit).strip() != b"commit":
        raise LibraryError("Requested identity is not an exact commit.")
    tree = _git(repository,"ls-tree","-z","--full-tree",commit,"--",*paths)
    objects = {}
    try:
        for entry in tree.split(b"\x00"):
            if not entry:
                continue
            metadata, path_bytes = entry.split(b"\t",1)
            mode, kind, oid = metadata.decode("ascii").split(" ")
            path = path_bytes.decode("utf-8")
            if path not in paths or path in objects or mode not in ("100644","100755") or kind != "blob" or not re.fullmatch(r"[0-9a-f]{"+str(len(commit))+r"}",oid):
                raise LibraryError("Selected source is not an exact regular blob.")
            objects[path] = {"path":path,"mode":mode,"object_id":oid}
    except (UnicodeError, ValueError) as exc:
        raise LibraryError("Invalid committed source listing.") from exc
    if set(objects) != set(paths):
        raise LibraryError("Selected path is absent from the exact commit.")
    sources = {}
    total = 0
    for path in paths:
        oid = objects[path]["object_id"]
        try:
            size = int(_git(repository,"cat-file","-s",oid).strip())
        except ValueError as exc:
            raise LibraryError("Invalid committed blob size.") from exc
        if not 0 < size <= MAX_SOURCE_BYTES or total+size > MAX_TOTAL_BYTES:
            raise LibraryError("Committed source exceeds Library bounds.")
        raw = _git(repository,"cat-file","blob",oid)
        if len(raw) != size or not _object_identity(raw,oid):
            raise LibraryError("Committed blob identity reconstruction failed.")
        sources[path] = raw
        total += size
    receipt = {"type":"bounded_committed_spine_library","version":1,"scope":"EXPLICIT_COMMITTED_BLOBS","commit":commit,"objects":[objects[path] for path in paths],"index":build_library(sources),**AUTHORITY}
    receipt["receipt_sha256"] = stable_hash(receipt)
    return receipt,sources


def build_committed_library(repository, commit, paths):
    """Construct a Library from exact selected committed blobs."""
    return _committed_snapshot(repository,commit,paths)[0]


def check_committed_library(repository, commit, paths, receipt):
    """Reconstruct independently declared source scope and compare the receipt."""
    try:
        return _same(build_committed_library(repository,commit,paths),receipt)
    except LibraryError:
        return False


def retrieve_committed_library(repository, commit, paths, receipt, query, *, limit=5):
    """Retrieve only after reconstructing the complete committed Library."""
    current,sources = _committed_snapshot(repository,commit,paths)
    if not _same(current,receipt):
        raise LibraryError("Committed Library receipt does not match reconstruction.")
    retrieval = retrieve_library(sources,current["index"],query,limit=limit)
    result = {"type":"bounded_committed_spine_library_retrieval","version":1,"commit":commit,"library_sha256":current["receipt_sha256"],"retrieval":retrieval,**AUTHORITY}
    return {**result,"receipt_sha256":stable_hash(result)}
