"""The script that puts owner, group, mode and mtime back after a file was written through the Access Point.

Shared by the restore and the ingest directions. Every value interpolated into the script is validated
against a strict pattern or shell-quoted; a ledger value that fails validation becomes a comment, not a
command.

``attrs_from_s3_metadata`` reads the POSIX metadata that AWS file services store as user-defined object
metadata (``file-owner``, ``file-group``, ``file-permissions``, ``file-mtime``; Amazon S3 Files documents
the first three, and the FSx for Lustre guide documents ``file-mtime`` as nanoseconds since the Unix epoch
with an ``ns`` suffix, milliseconds without one).
"""

from __future__ import annotations

import json
import re
import shlex
from datetime import datetime, timezone

_MODE = re.compile(r"^[0-7]{3,4}$")
_ID = re.compile(r"^[0-9]{1,10}$")
_FILE_PERMISSIONS = re.compile(r"^[0-7]{3,7}$")
_MTIME_NS = re.compile(r"^([0-9]{1,20})ns$")
_MTIME_MS = re.compile(r"^[0-9]{1,16}$")


def _comment_key(key: str) -> str:
    """A key as it may appear in a ``#`` comment: one line, control characters escaped.

    A key can contain a newline. ``shlex.quote`` is correct inside a command but a comment
    ends at the newline, so whatever follows would run as a command.
    """
    return json.dumps(key)


def attrs_from_s3_metadata(metadata: dict | None) -> dict:
    """``{uid, gid, mode, mtime}`` from the user metadata of an object, only for the values that parse.

    ``file-permissions`` holds the file type and permission bits (``0100644``); only the lower nine
    bits are kept, so a setuid, setgid or sticky bit in the source is not carried over.
    Returns ``{}`` when the object carries none of them.
    """
    meta = {str(k).lower(): str(v).strip() for k, v in (metadata or {}).items()}
    attrs: dict = {}
    owner, group = meta.get("file-owner", ""), meta.get("file-group", "")
    if _ID.match(owner):
        attrs["uid"] = int(owner)
    if _ID.match(group):
        attrs["gid"] = int(group)
    permissions = meta.get("file-permissions", "")
    if _FILE_PERMISSIONS.match(permissions):
        attrs["mode"] = format(int(permissions, 8) & 0o777, "03o")
    mtime = meta.get("file-mtime", "")
    seconds: float | None = None
    if m := _MTIME_NS.match(mtime):
        seconds = int(m.group(1)) / 1_000_000_000
    elif _MTIME_MS.match(mtime):
        seconds = int(mtime) / 1000
    if seconds is not None:
        try:
            attrs["mtime"] = datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            pass
    return attrs


def reapply_script(run_id: str, items: list[dict], *, subject: str = "restore") -> str:
    """Shell script that restores uid, gid, mode and mtime from the ledger."""
    lines = [
        "#!/bin/sh",
        f"# Reapply file attributes after {subject}. Run id: {run_id}",
        "# Run as root on a host that mounts the volume over NFS.",
        "# If the export policy rule that matches this host has superuser set to none, ONTAP maps root to an",
        "# anonymous user and chown can fail. Check the rule before running: vserver export-policy rule show",
        "# MOUNT_ROOT is the NFS mount of the volume's junction path. Read the path with:",
        "#   aws fsx describe-volumes --volume-ids <volume ID> --query 'Volumes[0].OntapConfiguration.JunctionPath'",
        "# This script puts back uid, gid, mode and mtime only. A Windows ACL and the NTFS owner are not stored",
        "# in the archive and are not restored: files on an NTFS-style volume keep the owner and ACL the Access",
        "# Point gave them when they were written.",
        "set -eu",
        ': "${MOUNT_ROOT:?set MOUNT_ROOT to the NFS mount point that corresponds to the Access Point root}"',
    ]
    for item in sorted(items, key=lambda i: i["key"]):
        key = item["key"]
        if ".." in key.split("/") or key.startswith("/"):
            lines.append(f"# skipped (unsafe key): {_comment_key(key)}")
            continue
        target = f'"$MOUNT_ROOT"/{shlex.quote(key)}'
        attrs = item.get("attrs") or {}
        uid, gid, mode, mtime = (attrs.get(n) for n in ("uid", "gid", "mode", "mtime"))
        if uid is None and gid is None and mode is None and mtime is None:
            lines.append(f"# no attributes recorded: {_comment_key(key)}")
            continue
        if _ID.match(str(uid)) and _ID.match(str(gid)):
            lines.append(f"chown {int(uid)}:{int(gid)} -- {target}")
        if mode is not None and _MODE.match(str(mode)):
            lines.append(f"chmod {mode} -- {target}")
        if mtime:
            try:
                datetime.fromisoformat(str(mtime).replace("Z", "+00:00"))
                lines.append(f"touch -d {shlex.quote(str(mtime))} -- {target}")
            except ValueError:
                lines.append(f"# unreadable mtime for {_comment_key(key)}")
    return "\n".join(lines) + "\n"
