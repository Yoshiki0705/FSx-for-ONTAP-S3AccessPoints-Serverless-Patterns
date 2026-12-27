"""Create an FSx for ONTAP volume clone through the Amazon FSx API.

The Step Functions FSx integration does not yet accept ``CloneConfiguration``
(checked 2026-11-26), so this function makes that one call. It needs no VPC and no
ONTAP credentials. ``requirements.txt`` pins a boto3 that knows ``CloneConfiguration``
(botocore 1.44.10 or later) because the Lambda runtime's bundled SDK can be older.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import boto3

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_REQUIRED = ("parentVolumeId", "svmId", "cloneName")


def handler(event: dict[str, Any], context: object) -> dict[str, str]:
    """Create the clone and return its volume ID.

    Args:
        event: ``parentVolumeId``, ``svmId``, ``cloneName``; optional ``snapshotId``
            and ``junctionPath`` (default ``/<cloneName>``).
        context: Lambda context (unused).

    Returns:
        ``{"volumeId": "fsvol-..."}``. The volume is still CREATING; the caller polls.

    Raises:
        ValueError: A required field is missing.
    """
    missing = [k for k in _REQUIRED if not event.get(k)]
    if missing:
        raise ValueError(f"missing fields: {', '.join(missing)}")

    clone: dict[str, str] = {"ParentVolumeId": event["parentVolumeId"]}
    if event.get("snapshotId"):
        clone["SnapshotId"] = event["snapshotId"]

    client = boto3.client("fsx")
    response = client.create_volume(
        # A retry of the same request returns the same volume instead of a second clone.
        ClientRequestToken=f"{event['cloneName']}-{event['parentVolumeId']}"[:63],
        VolumeType="ONTAP",
        Name=event["cloneName"],
        OntapConfiguration={
            "StorageVirtualMachineId": event["svmId"],
            "JunctionPath": event.get("junctionPath") or f"/{event['cloneName']}",
            "CloneConfiguration": clone,
        },
        Tags=[{"Key": "ManagedByStack", "Value": os.environ["MANAGED_BY_STACK"]}],
    )
    volume_id = response["Volume"]["VolumeId"]
    logger.info("clone requested: %s from %s", volume_id, event["parentVolumeId"])
    return {"volumeId": volume_id}
