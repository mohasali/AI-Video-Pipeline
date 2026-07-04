"""Object storage upload (Backblaze B2 via its S3-compatible API).

B2 speaks the S3 protocol, so we use the standard ``boto3`` client pointed at
the B2 endpoint. Finished videos are uploaded and a time-limited presigned
download URL is returned, which works for private buckets without exposing
long-lived credentials.
"""

import logging
import os

import boto3
from botocore.exceptions import BotoCoreError, ClientError

import config

logger = logging.getLogger(__name__)

# Uploaded videos are named "<job_id>_final.mp4"; job_id is the public handle
# used by the management endpoints.
OBJECT_SUFFIX = "_final.mp4"

_client = None


def build_object_key(job_id):
    """Map a job id to its object key in the bucket."""
    return f"{job_id}{OBJECT_SUFFIX}"


def _require_bucket():
    if not config.B2_BUCKET:
        raise RuntimeError("B2_BUCKET is not set (see .env.example).")
    return config.B2_BUCKET


def _is_not_found(error):
    """True if a ClientError represents a missing object (B2/S3 404)."""
    code = error.response.get("Error", {}).get("Code")
    return code in ("404", "NoSuchKey", "NotFound")


def get_client():
    """Lazily build the S3 client so imports never fail on missing config."""
    global _client
    if _client is None:
        if not (config.B2_KEY_ID and config.B2_APPLICATION_KEY and config.B2_ENDPOINT):
            raise RuntimeError(
                "Backblaze B2 credentials are not set (see .env.example): "
                "B2_KEY_ID, B2_APPLICATION_KEY, B2_ENDPOINT."
            )
        _client = boto3.client(
            "s3",
            endpoint_url=config.B2_ENDPOINT,
            aws_access_key_id=config.B2_KEY_ID,
            aws_secret_access_key=config.B2_APPLICATION_KEY,
            region_name=config.B2_REGION,
        )
    return _client


def upload_file(file_path, job_id):
    """Upload the finished video to B2 and return a presigned download URL.

    Returns None on any failure so the caller can fall back to keeping the
    file locally.
    """
    if not os.path.exists(file_path):
        logger.error("File to upload not found: %s", file_path)
        return None

    if not config.B2_BUCKET:
        logger.error("B2_BUCKET is not set (see .env.example).")
        return None

    object_key = build_object_key(job_id)

    try:
        client = get_client()
        logger.info("Uploading %s to B2 bucket '%s'...", file_path, config.B2_BUCKET)
        client.upload_file(
            file_path,
            config.B2_BUCKET,
            object_key,
            ExtraArgs={"ContentType": "video/mp4"},
        )

        download_url = client.generate_presigned_url(
            "get_object",
            Params={"Bucket": config.B2_BUCKET, "Key": object_key},
            ExpiresIn=config.B2_URL_EXPIRY,
        )
        logger.info("Upload complete: %s", object_key)
        return download_url

    except (BotoCoreError, ClientError, OSError) as e:
        logger.exception("B2 upload failed: %s", e)
        return None


def list_videos():
    """Return metadata for every uploaded video in the bucket.

    Each entry: {"job_id", "key", "size_bytes", "last_modified" (ISO 8601)}.
    Raises BotoCoreError/ClientError on storage failure so the caller can
    surface a 5xx.
    """
    client = get_client()
    bucket = _require_bucket()

    videos = []
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if not key.endswith(OBJECT_SUFFIX):
                continue  # ignore anything that isn't a rendered video
            videos.append(
                {
                    "job_id": key[: -len(OBJECT_SUFFIX)],
                    "key": key,
                    "size_bytes": obj["Size"],
                    "last_modified": obj["LastModified"].isoformat(),
                }
            )
    return videos


def video_exists(job_id):
    """Return True if a video for this job id exists in the bucket."""
    client = get_client()
    bucket = _require_bucket()
    try:
        client.head_object(Bucket=bucket, Key=build_object_key(job_id))
        return True
    except ClientError as e:
        if _is_not_found(e):
            return False
        raise


def get_download_url(job_id):
    """Return a presigned download URL, or None if the video doesn't exist."""
    if not video_exists(job_id):
        return None
    client = get_client()
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": _require_bucket(), "Key": build_object_key(job_id)},
        ExpiresIn=config.B2_URL_EXPIRY,
    )


def delete_video(job_id):
    """Delete a video from the bucket. Returns False if it didn't exist."""
    if not video_exists(job_id):
        return False
    client = get_client()
    client.delete_object(Bucket=_require_bucket(), Key=build_object_key(job_id))
    logger.info("Deleted video: %s", build_object_key(job_id))
    return True
