"""Smoke tests for the Backblaze B2 upload stage.

The boto3/S3 client is mocked, so these run offline with no bucket, no
credentials, and no network access. They verify the glue logic: object keys,
presigned-URL generation, and fail-soft error handling.
"""

from datetime import datetime
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

import storage


def _not_found():
    return ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject")


@pytest.fixture
def fake_video(tmp_path):
    path = tmp_path / "job_final.mp4"
    path.write_bytes(b"not really a video")
    return str(path)


@pytest.fixture
def fake_client(monkeypatch):
    """Inject a mock S3 client so get_client() never touches boto3/network."""
    client = MagicMock()
    client.generate_presigned_url.return_value = "https://s3.test/signed-download"
    monkeypatch.setattr(storage, "_client", client)
    return client


def test_upload_returns_presigned_url(fake_client, fake_video):
    url = storage.upload_file(fake_video, "abc123")
    assert url == "https://s3.test/signed-download"


def test_upload_uses_job_scoped_object_key(fake_client, fake_video):
    storage.upload_file(fake_video, "abc123")

    # Key passed to upload_file(...) is namespaced by job id
    up_args, up_kwargs = fake_client.upload_file.call_args
    assert "abc123_final.mp4" in up_args
    assert up_kwargs["ExtraArgs"]["ContentType"] == "video/mp4"

    # Presigned URL is generated for that same key in the configured bucket
    ps_kwargs = fake_client.generate_presigned_url.call_args.kwargs
    assert ps_kwargs["Params"]["Key"] == "abc123_final.mp4"
    assert ps_kwargs["Params"]["Bucket"] == "test-bucket"


def test_missing_file_returns_none(fake_client):
    assert storage.upload_file("/no/such/file.mp4", "abc123") is None
    fake_client.upload_file.assert_not_called()


def test_missing_bucket_returns_none(fake_client, fake_video, monkeypatch):
    monkeypatch.setattr(storage.config, "B2_BUCKET", "")
    assert storage.upload_file(fake_video, "abc123") is None
    fake_client.upload_file.assert_not_called()


def test_client_error_is_swallowed(fake_client, fake_video):
    fake_client.upload_file.side_effect = ClientError(
        {"Error": {"Code": "500", "Message": "boom"}}, "PutObject"
    )
    # Upload failures must not raise — the caller falls back to keeping the file.
    assert storage.upload_file(fake_video, "abc123") is None


# --- list / exists / download / delete ---

def test_list_videos_filters_and_maps(fake_client):
    paginator = MagicMock()
    paginator.paginate.return_value = [
        {
            "Contents": [
                {"Key": "abc_final.mp4", "Size": 123, "LastModified": datetime(2026, 1, 2)},
                {"Key": "notes.txt", "Size": 9, "LastModified": datetime(2026, 1, 2)},
            ]
        },
        {
            "Contents": [
                {"Key": "def_final.mp4", "Size": 456, "LastModified": datetime(2026, 1, 3)},
            ]
        },
    ]
    fake_client.get_paginator.return_value = paginator

    videos = storage.list_videos()

    # Only *_final.mp4 objects, mapped to job ids, across all pages
    assert [v["job_id"] for v in videos] == ["abc", "def"]
    assert videos[0]["size_bytes"] == 123
    assert videos[0]["last_modified"] == "2026-01-02T00:00:00"


def test_video_exists_true(fake_client):
    fake_client.head_object.return_value = {}
    assert storage.video_exists("abc") is True


def test_video_exists_false_on_404(fake_client):
    fake_client.head_object.side_effect = _not_found()
    assert storage.video_exists("abc") is False


def test_get_download_url_when_present(fake_client):
    fake_client.head_object.return_value = {}
    assert storage.get_download_url("abc") == "https://s3.test/signed-download"


def test_get_download_url_missing_returns_none(fake_client):
    fake_client.head_object.side_effect = _not_found()
    assert storage.get_download_url("abc") is None
    fake_client.generate_presigned_url.assert_not_called()


def test_delete_existing_video(fake_client):
    fake_client.head_object.return_value = {}
    assert storage.delete_video("abc") is True
    fake_client.delete_object.assert_called_once()
    assert fake_client.delete_object.call_args.kwargs["Key"] == "abc_final.mp4"


def test_delete_missing_video_returns_false(fake_client):
    fake_client.head_object.side_effect = _not_found()
    assert storage.delete_video("abc") is False
    fake_client.delete_object.assert_not_called()
