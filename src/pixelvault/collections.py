from __future__ import annotations

from typing import Any, AsyncIterator, Dict, Iterator, Optional, cast
from urllib.parse import quote

from ._core import Request, drop_none
from .types import Collection, CollectionDetail, CollectionPage, ListMeta


def _seg(value: str) -> str:
    return quote(value, safe="")


def _list_request(
    type: Optional[str], name: Optional[str], page: Optional[int], per_page: Optional[int]
) -> Request:
    params = drop_none({"type": type, "name": name, "page": page, "per_page": per_page})
    return Request("GET", "/v1/collections", params=params)


def _create_request(
    type: str,
    name: Optional[str],
    visibility: Optional[str],
    expires_in: Optional[int],
    metadata: Optional[Dict[str, Any]],
) -> Request:
    body = drop_none(
        {
            "type": type,
            "name": name,
            "visibility": visibility,
            "expires_in": expires_in,
            "metadata": metadata,
        }
    )
    return Request("POST", "/v1/collections", json=body)


def _page(body: Dict[str, Any], page: Optional[int], per_page: Optional[int]) -> CollectionPage:
    meta = cast(
        ListMeta,
        body.get("meta") or {"total": 0, "page": page or 1, "per_page": per_page or 0},
    )
    return {"data": body.get("data") or [], "meta": meta}


def _has_more(result: CollectionPage, page_no: int) -> bool:
    per_page = result["meta"].get("per_page") or len(result["data"])
    return bool(result["data"]) and page_no * per_page < result["meta"].get("total", 0)


class Collections:
    def __init__(self, client: Any) -> None:
        self._c = client

    def list(
        self,
        *,
        type: Optional[str] = None,
        name: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> CollectionPage:
        """One page of the project's collections, newest first, optionally filtered by exact
        ``type`` and/or ``name`` (a CI run id, a generation id, ...)."""
        return _page(self._c._send(_list_request(type, name, page, per_page)), page, per_page)

    def list_all(
        self,
        *,
        type: Optional[str] = None,
        name: Optional[str] = None,
        per_page: Optional[int] = None,
    ) -> Iterator[Collection]:
        """Iterate every collection across pages."""
        page_no = 1
        while True:
            result = self.list(type=type, name=name, page=page_no, per_page=per_page)
            yield from result["data"]
            if not _has_more(result, page_no):
                return
            page_no += 1

    def create(
        self,
        type: str,
        *,
        name: Optional[str] = None,
        visibility: Optional[str] = None,
        expires_in: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Collection:
        """Create a collection, or return the existing one with the same ``type`` and ``name``
        (the name is the idempotency key, e.g. a CI run id). Reusing one overwrites its
        ``visibility``, ``metadata`` and ``expires_in``. Upload into it with ``collection_id``
        (videos, audio, ``media.save``) or ``images.upload_batch``; members must share its
        visibility."""
        body = self._c._send(_create_request(type, name, visibility, expires_in, metadata))
        return cast(Collection, body["data"])

    def get(self, collection_id: str) -> CollectionDetail:
        """A collection with every member in ``assets`` (check each member's ``kind``).
        Member URLs are unsigned: for private members use the matching ``sign_url``."""
        body = self._c._send(Request("GET", f"/v1/collections/{_seg(collection_id)}"))
        return cast(CollectionDetail, body["data"])

    def close(self, collection_id: str) -> Collection:
        """Mark a collection closed. For ``ci_build`` collections every member is expired now
        and deleted by the hourly sweep; for other types it is only a marker."""
        body = self._c._send(Request("POST", f"/v1/collections/{_seg(collection_id)}/close"))
        return cast(Collection, body["data"])


class AsyncCollections:
    def __init__(self, client: Any) -> None:
        self._c = client

    async def list(
        self,
        *,
        type: Optional[str] = None,
        name: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> CollectionPage:
        return _page(
            await self._c._send(_list_request(type, name, page, per_page)), page, per_page
        )

    async def list_all(
        self,
        *,
        type: Optional[str] = None,
        name: Optional[str] = None,
        per_page: Optional[int] = None,
    ) -> AsyncIterator[Collection]:
        page_no = 1
        while True:
            result = await self.list(type=type, name=name, page=page_no, per_page=per_page)
            for item in result["data"]:
                yield item
            if not _has_more(result, page_no):
                return
            page_no += 1

    async def create(
        self,
        type: str,
        *,
        name: Optional[str] = None,
        visibility: Optional[str] = None,
        expires_in: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Collection:
        body = await self._c._send(_create_request(type, name, visibility, expires_in, metadata))
        return cast(Collection, body["data"])

    async def get(self, collection_id: str) -> CollectionDetail:
        body = await self._c._send(Request("GET", f"/v1/collections/{_seg(collection_id)}"))
        return cast(CollectionDetail, body["data"])

    async def close(self, collection_id: str) -> Collection:
        body = await self._c._send(
            Request("POST", f"/v1/collections/{_seg(collection_id)}/close")
        )
        return cast(Collection, body["data"])
