"""Fargate task for files above the Lambda threshold (default 5 GiB).

Reads ``TASK_INPUT`` (JSON, set by the state machine) and runs one of these modes:

* ``archive``       hash the file through the Access Point, write the digests to the ledger, then
                    copy it to the archive bucket with a multipart ``UploadPartCopy`` and
                    ``ChecksumAlgorithm=CRC64NVME`` (``FULL_OBJECT``, equal to the whole-file CRC)
* ``second``        copy to the second bucket (the ledger already holds the digests)
* ``restore``       copy from the archive bucket back to the Access Point
* ``verify_restore`` read the restored file back through the Access Point, hash it, compare with
                    the ledger, set ``RESTORE_VERIFIED`` or ``RESTORE_MISMATCH``

* ``ingest``         copy an object of the source bucket to the Access Point (multipart ``UploadPartCopy``;
                    ``CopySourceIfMatch`` pins the ETag seen at listing time)
* ``verify_ingest``  read the ingested file back through the Access Point and compare it with the source
                    checksum (the source is hashed here when the ledger holds none), set
                    ``INGEST_VERIFIED`` or ``INGEST_MISMATCH``

Exit codes: 0 done, 2 bad input, 3 the source changed (set aside as ``CHANGED``), 4 the restored file
does not match the ledger (``RESTORE_MISMATCH``), 5 the target key appeared on the Access Point after the
state machine's last check (nothing was written), 1 any other failure. A non-zero exit makes ``ecs:runTask.sync`` fail, and the state machine's Catch handles it.
"""

from __future__ import annotations

import json
import logging
import os
import sys

from shared.archive_verify import ledger as L
from shared.archive_verify.checksums import CRC64NVME, hash_stream
from shared.archive_verify.ingest import verify_ingested
from shared.archive_verify.ledger import Ledger
from shared.archive_verify.plan import etag_equal
from shared.archive_verify.restore_verify import verify_restored
from shared.exceptions import S3ApHelperError
from shared.s3ap_helper import S3ApHelper

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("archive-task")

EXIT_OK, EXIT_ERROR, EXIT_BAD_INPUT, EXIT_CHANGED, EXIT_MISMATCH, EXIT_EXISTS = 0, 1, 2, 3, 4, 5
_NOT_FOUND = ("404", "NoSuchKey", "NotFound")
PART_SIZE = 64 * 1024 * 1024
HASH_READ_BYTES = 16 * 1024 * 1024


def _extra_args(copy: dict, *, with_checksum: bool) -> dict:
    args = {
        "CopySourceIfMatch": copy["ifMatch"],
        "StorageClass": copy["storageClass"],
        "ContentType": copy["contentType"],
        "Metadata": copy["metadata"],
        "MetadataDirective": "REPLACE",
    }
    if with_checksum:
        args["ChecksumAlgorithm"] = CRC64NVME
    return args


def run_archive(task: dict, helper: S3ApHelper, ledger: Ledger) -> int:
    run_id, item, copy = task["runId"], task["item"], task["copy"]
    key, size, etag = item["key"], int(item["size"]), item["etag"]

    head = helper.head_object(key)
    if not etag_equal(head["ETag"], etag) or int(head["ContentLength"]) != size:
        ledger.update(run_id, key, L.CHANGED, reason="source changed before hashing")
        return EXIT_CHANGED
    digest = hash_stream(helper.streaming_download(key, HASH_READ_BYTES))
    after = helper.head_object(key)
    if digest.size != size or not etag_equal(after["ETag"], etag):
        ledger.update(run_id, key, L.CHANGED, reason="source changed while it was being read")
        return EXIT_CHANGED
    ledger.update(run_id, key, L.RECORDED, **digest.as_ledger())
    logger.info("hashed %s bytes; copying with %s", size, CRC64NVME)
    helper.copy_between(
        helper.bucket_param,
        key,
        copy["bucket"],
        copy["key"],
        _extra_args(copy, with_checksum=True),
        multipart_threshold=1,  # the Lambda path handles everything below the threshold
        multipart_chunksize=PART_SIZE,
    )
    ledger.update(run_id, key, L.COPIED, only_if_status=L.RECORDED, copiedAt=L.now_iso())
    return EXIT_OK


def run_second(task: dict, helper: S3ApHelper, ledger: Ledger) -> int:
    copy = task["secondCopy"]
    helper.copy_between(
        helper.bucket_param,
        task["item"]["key"],
        copy["bucket"],
        copy["key"],
        _extra_args(copy, with_checksum=True),
        multipart_threshold=1,
        multipart_chunksize=PART_SIZE,
    )
    return EXIT_OK


def _target_exists(helper: S3ApHelper, key: str) -> bool:
    """True when the Access Point has ``key``. Any error other than "not found" is raised: a check that
    could not be made is not a license to write."""
    try:
        helper.head_object(key)
        return True
    except S3ApHelperError as e:
        if e.error_code in _NOT_FOUND:
            return False
        raise


def run_restore(task: dict, helper: S3ApHelper, ledger: Ledger) -> int:
    copy = task["copy"]
    # The Access Point cannot refuse an overwrite itself (no conditional writes). The state machine checked
    # before it started this task; a task takes time to start, so check once more right before writing.
    if task.get("allowOverwrite") is not True and _target_exists(helper, copy["key"]):
        logger.error("the target key appeared after the last check; not overwriting it")
        return EXIT_EXISTS
    helper.copy_between(
        copy["copySource"].split("/", 1)[0],
        copy["copySource"].split("/", 1)[1],
        helper.bucket_param,
        copy["key"],
        {},
        multipart_threshold=1,
        multipart_chunksize=PART_SIZE,
    )
    return EXIT_OK


def run_verify_restore(task: dict, helper: S3ApHelper, ledger: Ledger) -> int:
    result = verify_restored(helper, ledger, task["runId"], task["key"], task["restoreRunId"])
    logger.info("restore check: %s", result)
    return EXIT_OK if result["status"] == L.RESTORE_VERIFIED else EXIT_MISMATCH


def run_ingest(task: dict, helper: S3ApHelper, ledger: Ledger) -> int:
    item = task["item"]
    if _target_exists(helper, item["key"]):  # ingest never overwrites; see run_restore
        logger.error("the target key appeared after the last check; not overwriting it")
        return EXIT_EXISTS
    helper.copy_between(
        item["sourceBucket"],
        item["sourceKey"],
        helper.bucket_param,
        item["key"],
        {"CopySourceIfMatch": item["etag"]},
        multipart_threshold=1,
        multipart_chunksize=PART_SIZE,
    )
    return EXIT_OK


def run_verify_ingest(task: dict, helper: S3ApHelper, ledger: Ledger) -> int:
    import boto3

    result = verify_ingested(helper, boto3.client("s3"), ledger, task["runId"], task["key"])
    logger.info("ingest check: %s", result)
    return EXIT_OK if result["status"] == L.INGEST_VERIFIED else EXIT_MISMATCH


def main() -> int:
    try:
        mode = os.environ["TASK_MODE"]
        task = json.loads(os.environ["TASK_INPUT"])
        access_point = os.environ["ACCESS_POINT"]
        ledger = Ledger(os.environ["LEDGER_TABLE"])
    except (KeyError, json.JSONDecodeError) as e:
        logger.error("bad input: %s", e)
        return EXIT_BAD_INPUT
    helper = S3ApHelper(access_point)
    runners = {
        "archive": run_archive,
        "second": run_second,
        "restore": run_restore,
        "verify_restore": run_verify_restore,
        "ingest": run_ingest,
        "verify_ingest": run_verify_ingest,
    }
    if mode not in runners:
        logger.error("unknown TASK_MODE %r", mode)
        return EXIT_BAD_INPUT
    try:
        return runners[mode](task, helper, ledger)
    except S3ApHelperError as e:
        logger.error("S3 error (%s): %s", e.error_code, e)
        return EXIT_ERROR
    except Exception:  # noqa: BLE001 - the exit code is the contract
        logger.exception("unexpected failure")
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
