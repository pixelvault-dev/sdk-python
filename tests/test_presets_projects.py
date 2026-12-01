from __future__ import annotations

import json

import httpx
import pytest

from pixelvault import AsyncPixelVault, PixelVault


def make(handler):
    return PixelVault(
        api_key="pv_live_test",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def amake(handler):
    return AsyncPixelVault(
        api_key="pv_live_test",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


PRESET = {
    "name": "avatar",
    "params": {"w": 256, "h": 256, "fit": "cover", "gravity": "face", "dpr": 2, "fmt": "auto"},
    "created_at": "2026-11-26T00:00:00Z",
    "updated_at": "2026-11-26T00:00:00Z",
}

PROJECT = {
    "id": "proj/1",
    "name": "Main",
    "strict_transforms": False,
    "created_at": "2026-11-26T00:00:00Z",
    "current": True,
}


def test_presets_list_upsert_delete():
    seen = []

    def handler(req):
        seen.append(req)
        if req.method == "GET":
            return httpx.Response(
                200,
                json={
                    "data": [PRESET],
                    "meta": {
                        "limit": 5,
                        "total": 1,
                        "strict_transforms": False,
                        "builtin_presets": ["s", "m", "l", "social", "square", "portrait"],
                    },
                },
            )
        if req.method == "PUT":
            return httpx.Response(201, json={"data": PRESET, "meta": {"limit": 5}})
        return httpx.Response(200, json={"data": {"deleted": True, "name": "avatar"}})

    pv = make(handler)
    listed = pv.presets.list()
    saved = pv.presets.upsert("avatar", PRESET["params"])
    pv.presets.delete("avatar")

    assert listed["meta"]["limit"] == 5
    assert listed["data"][0]["name"] == "avatar"
    assert saved["name"] == "avatar"
    assert seen[1].url.path == "/v1/presets/avatar"
    assert json.loads(seen[1].content) == {"params": PRESET["params"]}
    assert seen[2].method == "DELETE"


def test_media_save_detects_kind_and_sends_retry_key():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(201, json={"data": {"id": "vid_1", "kind": "video", "url": "https://img/v.mp4"}})

    pv = make(handler)
    saved = pv.media.save(
        url="https://replicate.delivery/out.mp4",
        social_ready=True,
        idempotency_key="run-7f3a",
    )

    assert saved["kind"] == "video"
    assert seen[0].method == "POST" and seen[0].url.path == "/v1/media"
    assert json.loads(seen[0].content) == {"url": "https://replicate.delivery/out.mp4", "social_ready": True}
    assert seen[0].headers["Idempotency-Key"] == "run-7f3a"
    with pytest.raises(ValueError):
        pv.media.save()
    with pytest.raises(ValueError):
        pv.media.save(url="https://a/b.png", data="iVBOR")


@pytest.mark.asyncio
async def test_async_media_save_with_data():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(201, json={"data": {"id": "img_1", "kind": "image"}})

    pv = amake(handler)
    saved = await pv.media.save(data="data:image/png;base64,iVBOR", filename="a.png")

    assert saved["kind"] == "image"
    assert json.loads(seen[0].content) == {"data": "data:image/png;base64,iVBOR", "filename": "a.png"}
    assert "Idempotency-Key" not in seen[0].headers


COLLECTION = {
    "id": "col_1",
    "type": "ci_build",
    "name": "gh-run-42",
    "visibility": "public",
    "metadata": {"pr_number": 42},
    "expires_at": None,
    "closed_at": None,
    "created_at": "2026-12-01T00:00:00Z",
}


def test_collections_create_get_close_and_paginate():
    seen = []

    def handler(req):
        seen.append(req)
        path = req.url.path
        if req.method == "GET" and path == "/v1/collections":
            page = int(req.url.params.get("page", "1"))
            ids = {1: ["col_1", "col_2"], 2: ["col_3"]}[page]
            return httpx.Response(
                200,
                json={
                    "data": [dict(COLLECTION, id=i) for i in ids],
                    "meta": {"page": page, "per_page": 2, "total": 3},
                },
            )
        if req.method == "POST" and path == "/v1/collections":
            return httpx.Response(201, json={"data": COLLECTION})
        if req.method == "GET":
            asset = {"id": "vid_1", "kind": "video", "url": "https://img/v.mp4"}
            return httpx.Response(200, json={"data": dict(COLLECTION, assets=[asset], images=[])})
        return httpx.Response(200, json={"data": dict(COLLECTION, closed_at="2026-12-01T01:00:00Z")})

    pv = make(handler)
    created = pv.collections.create("ci_build", name="gh-run-42", metadata={"pr_number": 42})
    detail = pv.collections.get("col_1")
    closed = pv.collections.close("col_1")
    ids = [c["id"] for c in pv.collections.list_all(type="ci_build", per_page=2)]

    assert created["id"] == "col_1"
    assert json.loads(seen[0].content) == {"type": "ci_build", "name": "gh-run-42", "metadata": {"pr_number": 42}}
    assert detail["assets"][0]["kind"] == "video"
    assert seen[2].method == "POST" and seen[2].url.path == "/v1/collections/col_1/close"
    assert closed["closed_at"] is not None
    assert ids == ["col_1", "col_2", "col_3"]
    assert dict(seen[3].url.params) == {"type": "ci_build", "page": "1", "per_page": "2"}
    assert len(seen) == 5  # stops after the page that reaches `total`


@pytest.mark.asyncio
async def test_async_collections_list_filters_by_name():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"data": [COLLECTION], "meta": {"page": 1, "per_page": 20, "total": 1}})

    pv = amake(handler)
    page = await pv.collections.list(name="gh-run-42")
    found = [c async for c in pv.collections.list_all(name="gh-run-42")]

    assert page["data"][0]["name"] == "gh-run-42"
    assert dict(seen[0].url.params) == {"name": "gh-run-42"}
    assert [c["id"] for c in found] == ["col_1"]


def test_projects_crud_and_strict_transforms():
    seen = []

    def handler(req):
        seen.append(req)
        if req.method == "GET":
            return httpx.Response(200, json={"data": [PROJECT], "meta": {"limit": 1, "total": 1}})
        if req.method == "POST":
            return httpx.Response(201, json={"data": {**PROJECT, "id": "proj_2", "name": "Staging"}})
        if req.method == "PATCH":
            return httpx.Response(200, json={"data": {**PROJECT, "strict_transforms": True}})
        return httpx.Response(200, json={"data": {"deleted": True, "id": "proj/1"}})

    pv = make(handler)
    listed = pv.projects.list()
    created = pv.projects.create("Staging")
    updated = pv.projects.update("proj/1", strict_transforms=True)
    pv.projects.delete("proj/1")

    assert listed["meta"]["limit"] == 1
    assert created["id"] == "proj_2"
    assert updated["strict_transforms"] is True
    assert seen[2].url.raw_path == b"/v1/projects/proj%2F1"
    assert json.loads(seen[2].content) == {"strict_transforms": True}
    assert seen[3].method == "DELETE"


def test_sign_url_with_transforms():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(
            200,
            json={
                "data": {
                    "url": "https://img.pixelvault.dev/p/cp/i/img_1.png?token=sig&expires=1900000000&w=800&fmt=auto",
                    "expires": 1900000000,
                    "expires_at": "2026-11-26T12:00:00Z",
                }
            },
        )

    pv = make(handler)
    signed = pv.images.sign_url(
        "img_1",
        1800,
        transforms={"w": 800, "fmt": "auto", "watermark": "img_logo.png"},
    )
    assert "w=800" in signed["url"]
    assert json.loads(seen[0].content) == {
        "expires_in": 1800,
        "transforms": {"w": 800, "fmt": "auto", "watermark": "img_logo.png"},
    }


@pytest.mark.asyncio
async def test_async_presets_projects_and_sign_url():
    seen = []

    def handler(req):
        seen.append(req)
        if req.url.path == "/v1/presets":
            return httpx.Response(
                200,
                json={
                    "data": [PRESET],
                    "meta": {"limit": 5, "total": 1, "strict_transforms": True, "builtin_presets": ["s"]},
                },
            )
        if req.url.path == "/v1/presets/avatar" and req.method == "PUT":
            return httpx.Response(200, json={"data": PRESET})
        if req.url.path == "/v1/presets/avatar" and req.method == "DELETE":
            return httpx.Response(200, json={"data": {"deleted": True, "name": "avatar"}})
        if req.url.path == "/v1/projects/proj_1" and req.method == "PATCH":
            return httpx.Response(200, json={"data": {**PROJECT, "id": "proj_1", "strict_transforms": True}})
        return httpx.Response(
            200,
            json={"data": {"url": "https://img.pixelvault.dev/p/cp/i/img_1.png?token=sig&expires=1900000000", "expires": 1900000000}},
        )

    async with amake(handler) as pv:
        listed = await pv.presets.list()
        saved = await pv.presets.upsert("avatar", {"w": 256})
        await pv.presets.delete("avatar")
        updated = await pv.projects.update("proj_1", strict_transforms=True)
        signed = await pv.images.sign_url("img_1", transforms={"size": "avatar", "dpr": 2})

    assert listed["meta"]["strict_transforms"] is True
    assert saved["name"] == "avatar"
    assert updated["strict_transforms"] is True
    assert signed["expires"] == 1900000000
    assert json.loads(seen[-1].content) == {"transforms": {"size": "avatar", "dpr": 2}}
