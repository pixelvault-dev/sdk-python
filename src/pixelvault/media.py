from __future__ import annotations

from typing import Any, Dict, Optional, Union, cast

from ._core import Request, drop_none
from .types import Audio, Image, Video

MediaAsset = Union[Image, Video, Audio]


def save_request(
    *,
    url: Optional[str],
    data: Optional[str],
    filename: Optional[str],
    visibility: Optional[str],
    sign_expires_in: Optional[int],
    expires_in: Optional[int],
    folder: Optional[str],
    collection_id: Optional[str],
    metadata: Optional[Dict[str, Any]],
    describe: Optional[bool],
    dedupe: Optional[bool],
    social_ready: Optional[bool],
    transcribe: Optional[bool],
    normalize: Optional[bool],
    idempotency_key: Optional[str],
) -> Request:
    if (url is None) == (data is None):
        raise ValueError("Pass exactly one of url or data.")
    body = drop_none(
        {
            "url": url,
            "data": data,
            "filename": filename,
            "visibility": visibility,
            "sign_expires_in": sign_expires_in,
            "expires_in": expires_in,
            "folder": folder,
            "collection_id": collection_id,
            "metadata": metadata,
            "describe": describe,
            "dedupe": dedupe,
            "social_ready": social_ready,
            "transcribe": transcribe,
            "normalize": normalize,
        }
    )
    headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
    return Request("POST", "/v1/media", json=body, headers=headers)


class Media:
    def __init__(self, client: Any) -> None:
        self._c = client

    def save(
        self,
        *,
        url: Optional[str] = None,
        data: Optional[str] = None,
        filename: Optional[str] = None,
        visibility: Optional[str] = None,
        sign_expires_in: Optional[int] = None,
        expires_in: Optional[int] = None,
        folder: Optional[str] = None,
        collection_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        describe: Optional[bool] = None,
        dedupe: Optional[bool] = None,
        social_ready: Optional[bool] = None,
        transcribe: Optional[bool] = None,
        normalize: Optional[bool] = None,
        idempotency_key: Optional[str] = None,
    ) -> MediaAsset:
        """Save an image, PDF, video or audio file from a ``url`` or base64 ``data``.

        PixelVault detects the type from the file's bytes and stores it as ``images.upload``,
        ``videos.upload`` or ``audio.upload`` would, so check ``["kind"]`` on the result
        (``image``, ``document``, ``video`` or ``audio``). Use it to keep an AI provider's
        output link before it expires. Pass exactly one of ``url`` or ``data`` (base64 or a
        ``data:`` URL, up to 10 MB decoded). Type-specific options (``describe``/``dedupe``
        for images, ``social_ready``/``normalize`` for video, ``transcribe`` for audio) are
        ignored for other types. Needs a secret API key.
        """
        req = save_request(
            url=url,
            data=data,
            filename=filename,
            visibility=visibility,
            sign_expires_in=sign_expires_in,
            expires_in=expires_in,
            folder=folder,
            collection_id=collection_id,
            metadata=metadata,
            describe=describe,
            dedupe=dedupe,
            social_ready=social_ready,
            transcribe=transcribe,
            normalize=normalize,
            idempotency_key=idempotency_key,
        )
        return cast(MediaAsset, self._c._send(req)["data"])


class AsyncMedia:
    def __init__(self, client: Any) -> None:
        self._c = client

    async def save(
        self,
        *,
        url: Optional[str] = None,
        data: Optional[str] = None,
        filename: Optional[str] = None,
        visibility: Optional[str] = None,
        sign_expires_in: Optional[int] = None,
        expires_in: Optional[int] = None,
        folder: Optional[str] = None,
        collection_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        describe: Optional[bool] = None,
        dedupe: Optional[bool] = None,
        social_ready: Optional[bool] = None,
        transcribe: Optional[bool] = None,
        normalize: Optional[bool] = None,
        idempotency_key: Optional[str] = None,
    ) -> MediaAsset:
        """Async :meth:`Media.save`."""
        req = save_request(
            url=url,
            data=data,
            filename=filename,
            visibility=visibility,
            sign_expires_in=sign_expires_in,
            expires_in=expires_in,
            folder=folder,
            collection_id=collection_id,
            metadata=metadata,
            describe=describe,
            dedupe=dedupe,
            social_ready=social_ready,
            transcribe=transcribe,
            normalize=normalize,
            idempotency_key=idempotency_key,
        )
        return cast(MediaAsset, (await self._c._send(req))["data"])
