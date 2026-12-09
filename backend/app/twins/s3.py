"""Двойник S3: PUT/GET/DELETE объектов по presigned URL с проверкой подписи SigV4.

Ведёт себя как бакет с публичным чтением: GET без подписи отдаёт файл (так фото
показываются в ленте), запись и удаление — только по подписанной ссылке.
Файлы лежат в data/s3/{bucket}/.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse

from ..config import get_settings
from ..storage import verify

router = APIRouter(prefix="/twin/s3", include_in_schema=False)

TYPES = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def _path(bucket: str, key: str) -> Path:
    s = get_settings()
    if bucket != s.s3_bucket:
        raise HTTPException(404, "NoSuchBucket")
    root = (s.data_dir / "s3" / bucket).resolve()
    p = (root / key).resolve()
    if root not in p.parents:
        raise HTTPException(400, "InvalidKey")
    return p


def _check(request: Request, method: str) -> None:
    s = get_settings()
    err = verify(method, request.url.path, dict(request.query_params), request.headers.get("host", ""),
                 s.s3_secret_key, s.s3_region, s.s3_access_key)
    if err:
        raise HTTPException(403, err)


@router.put("/{bucket}/{key:path}")
async def put_object(bucket: str, key: str, request: Request):
    _check(request, "PUT")
    p = _path(bucket, key)
    body = await request.body()
    if len(body) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "EntityTooLarge")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)
    return Response(status_code=200, headers={"ETag": f'"{len(body)}"'})


@router.get("/{bucket}/{key:path}")
async def get_object(bucket: str, key: str):
    p = _path(bucket, key)
    if not p.is_file():
        raise HTTPException(404, "NoSuchKey")
    return FileResponse(p, media_type=TYPES.get(p.suffix.lower(), "application/octet-stream"),
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.delete("/{bucket}/{key:path}")
async def delete_object(bucket: str, key: str, request: Request):
    _check(request, "DELETE")
    p = _path(bucket, key)
    p.unlink(missing_ok=True)
    return Response(status_code=204)
