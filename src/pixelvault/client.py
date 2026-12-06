from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator, Dict, Iterator, List, Mapping, Optional

import httpx

from . import _resources as r
from ._core import (
    DEFAULT_BASE_URL,
    FileInput,
    Request,
    backoff,
    error_from,
    headers_for,
    network_error,
    resolve_api_key,
    retryable,
)
from .errors import PixelVaultError
from .videos import AsyncVideos, Videos
from .audio import AsyncAudioFiles, AudioFiles
from .exports import AsyncExports, Exports
from .custom_domains import AsyncCustomDomains, CustomDomains
from .presets import AsyncPresets, Presets
from .projects import AsyncProjects, Projects
from .media import AsyncMedia, Media
from .collections import AsyncCollections, Collections
from .types import (
    ApiKey,
    CreatedKey,
    DeviceLoginResult,
    GeneratedImage,
    Image,
    ImagePage,
    JsonDict,
    SignedUrl,
    Usage,
)


class _Config:
    def __init__(
        self,
        api_key: Optional[str],
        base_url: str,
        max_retries: int,
        timeout: float,
    ) -> None:
        self.api_key = resolve_api_key(api_key)
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self.timeout = timeout

    def build(self, http: Any, req: Request) -> httpx.Request:
        built: httpx.Request = http.build_request(
            req.method,
            self.base_url + req.path,
            params=req.params or None,
            json=req.json,
            files=req.files,
            data=req.data,
            content=req.content,
            headers=headers_for(self.api_key, req),
            timeout=max(self.timeout, req.min_timeout or 0.0),
        )
        return built


def _body(res: httpx.Response, response_bytes: bool = False) -> Any:
    if response_bytes:
        return res.content
    if not res.content:
        return {}
    body: Dict[str, Any] = res.json()
    return body


class PixelVault:
    """Synchronous client. Use as a context manager or call :meth:`close`."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        max_retries: int = 2,
        timeout: float = 60.0,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._cfg = _Config(api_key, base_url, max_retries, timeout)
        self._http = http_client or httpx.Client()
        self.images = _Images(self)
        self.exports = Exports(self)
        self.videos = Videos(self)
        self.audio = AudioFiles(self)
        self.usage = _Usage(self)
        self.keys = _Keys(self)
        self.custom_domains = CustomDomains(self)
        self.presets = Presets(self)
        self.projects = Projects(self)
        self.media = Media(self)
        self.collections = Collections(self)

    def __enter__(self) -> "PixelVault":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def _send(self, req: Request) -> Any:
        attempt = 0
        while True:
            try:
                res = self._http.send(self._cfg.build(self._http, req))
            except httpx.HTTPError as exc:
                if attempt < self._cfg.max_retries and req.method in ("GET", "DELETE"):
                    time.sleep(backoff(attempt, None) or 0)
                    attempt += 1
                    continue
                raise network_error(exc) from exc
            if res.is_success:
                return _body(res, req.response_bytes)
            if attempt < self._cfg.max_retries and retryable(req.method, res.status_code):
                wait = backoff(attempt, res)
                if wait is not None:
                    time.sleep(wait)
                    attempt += 1
                    continue
            raise error_from(res)

    def register(self, email: str, password: Optional[str] = None) -> JsonDict:
        """Create an account. Returns a first live API key once; store it."""
        return r.data(self._send(r.register(email, password)))  # type: ignore[no-any-return]

    def device_login_start(self, email: str) -> None:
        """Step 1 of device login: email a one-time code."""
        self._send(r.device_start(email))

    def device_login_complete(
        self,
        email: str,
        code: str,
        *,
        label: Optional[str] = None,
        replace_existing: Optional[bool] = None,
    ) -> DeviceLoginResult:
        """Step 2: trade the emailed code for an API key (shown once)."""
        return r.data(  # type: ignore[no-any-return]
            self._send(r.device_complete(email, code, label, replace_existing))
        )


class _Images:
    def __init__(self, c: PixelVault) -> None:
        self._c = c

    def upload(
        self,
        file: Optional[FileInput] = None,
        *,
        url: Optional[str] = None,
        filename: Optional[str] = None,
        content_type: Optional[str] = None,
        folder: Optional[str] = None,
        visibility: Optional[str] = None,
        sign_expires_in: Optional[int] = None,
        expires_in: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        describe: bool = False,
    ) -> Image:
        """Upload bytes, a path or a file object, or import a remote ``url``.

        Without an API key the upload is anonymous and expires after 30 days.
        ``metadata`` (a JSON object, up to 50 top-level keys / 4 KB) is stored with the image
        and filterable via ``list(metadata=...)``; it needs an API key and is ignored if the
        upload returns an existing image (use ``update_metadata``).

        ``describe=True`` generates an AI description (alt text, caption, OCR text) in the
        background (secret key + verified email; free 20 in total, Starter 1,000/mo, Pro 10,000/mo).
        The returned image has ``["description"]["status"] == "pending"`` (or ``["describe_skipped"]``);
        use ``wait_for_description(id)``.
        """
        req = r.upload(
            file=file,
            url=url,
            filename=filename,
            content_type=content_type,
            folder=folder,
            visibility=visibility,
            sign_expires_in=sign_expires_in,
            expires_in=expires_in,
            metadata=metadata,
            describe=describe,
        )
        return r.data(self._c._send(req))  # type: ignore[no-any-return]

    def generate(
        self,
        prompt: str,
        *,
        model: Optional[str] = None,
        folder: Optional[str] = None,
        visibility: Optional[str] = None,
        expires_in: Optional[int] = None,
        sign_expires_in: Optional[int] = None,
    ) -> GeneratedImage:
        """Generate an image from ``prompt`` and host it in one call.

        Spends credits from the account's monthly grant (Free 10, Starter 300, Pro 1,500).
        ``model`` defaults to ``flux-1-schnell`` (1 credit, every plan). On Starter and Pro:
        ``sdxl-lightning`` and ``sdxl-base`` (1), ``lucid-origin`` and ``phoenix-1.0``
        (Leonardo, 20), ``nano-banana-2-lite`` and ``nano-banana-2.1`` (30), ``nano-banana``
        (35), ``nano-banana-2`` (60), ``nano-banana-pro`` (115) and ``gpt-image-2`` (190).
        Premium (OpenRouter) models share a 1,000 credits/day account limit (429
        ``rate_limit_exceeded`` with ``Retry-After``). All outputs are 1024x1024.
        The result is a normal image plus ``["generation"]`` with the credits charged and left.
        Needs a secret key and a verified email. A failed generation is refunded, and a
        lost response is never retried, so it cannot be charged twice. Most models take
        3-15 s, ``gpt-image-2`` about 90 s, so this call uses a timeout of at least 180 s.
        """
        req = r.generate(prompt, model, folder, visibility, expires_in, sign_expires_in)
        return r.data(self._c._send(req))  # type: ignore[no-any-return]

    def upload_batch(
        self, collection: Dict[str, Any], images: List[Dict[str, Any]]
    ) -> JsonDict:
        """Up to 50 images in one collection. Fields use the API's snake_case names."""
        return r.data(self._c._send(r.batch(collection, images)))  # type: ignore[no-any-return]

    def list(
        self,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        q: Optional[str] = None,
    ) -> ImagePage:
        """One page of images. ``metadata`` keeps only images whose custom metadata contains
        every key/value given (typed match; nested objects match by containment). ``q`` is a
        full-text search over the AI description (alt text, caption, OCR text), best match first."""
        return r.page(self._c._send(r.list_images(page, per_page, metadata, q)), page, per_page)

    def list_all(
        self,
        per_page: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        q: Optional[str] = None,
    ) -> Iterator[Image]:
        """Iterate every image across pages."""
        page_no = 1
        while True:
            result = self.list(page_no, per_page, metadata, q)
            yield from result["data"]
            if not r.has_more(result, page_no):
                return
            page_no += 1

    def wait_for_description(
        self, image_id: str, timeout: float = 40.0, interval: float = 2.0
    ) -> Optional[Dict[str, Any]]:
        """Wait for an AI description (``upload(describe=True)``) to finish.

        Returns the final description (``done`` or ``failed``), the last ``pending`` state when
        ``timeout`` seconds run out, or ``None`` if the image has no description. The API reports
        a description whose job never finished as ``failed``, so a lost job can't wait forever.
        """
        deadline = time.monotonic() + timeout
        while True:
            desc = self.get(image_id).get("description")
            if not desc or desc.get("status") != "pending" or time.monotonic() >= deadline:
                return desc
            time.sleep(interval)

    def get(self, image_id: str) -> Image:
        return r.data(self._c._send(r.get_image(image_id)))  # type: ignore[no-any-return]

    def update_metadata(
        self, image_id: str, metadata: Optional[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """Replace an image's custom metadata and return the stored value.

        The object REPLACES the stored one (it is not merged), so send every key to keep;
        ``None`` clears it.
        """
        body = self._c._send(r.update_metadata(image_id, metadata))
        return r.data(body).get("metadata")  # type: ignore[no-any-return]

    def delete(self, image_id: str, delete_token: Optional[str] = None) -> None:
        """Delete an image. For a keyless (``anon_``) upload pass the
        ``delete_token`` its upload returned; no API key is needed then."""
        self._c._send(r.delete_image(image_id, delete_token))

    def sign_url(
        self,
        image_id: str,
        expires_in: Optional[int] = None,
        *,
        transforms: Optional[Mapping[str, Any]] = None,
    ) -> SignedUrl:
        """Signed URL for a private image (60-2592000 seconds, default 3600).

        Pass ``transforms`` (e.g. ``{"w": 800, "fmt": "auto"}``) to sign raster transforms into the URL.
        """
        return r.data(self._c._send(r.sign_url(image_id, expires_in, transforms)))  # type: ignore[no-any-return]


class _Usage:
    def __init__(self, c: PixelVault) -> None:
        self._c = c

    def get(self) -> Usage:
        """Plan, usage, limits and what is left this month."""
        return r.data(self._c._send(r.get_usage()))  # type: ignore[no-any-return]


class _Keys:
    def __init__(self, c: PixelVault) -> None:
        self._c = c

    def list(self) -> List[ApiKey]:
        return r.data(self._c._send(r.list_keys()))  # type: ignore[no-any-return]

    def create(
        self, label: Optional[str] = None, environment: Optional[str] = None
    ) -> CreatedKey:
        """Mint a secret key. The raw key is in the response once and never again."""
        return r.data(self._c._send(r.create_key(label, environment)))  # type: ignore[no-any-return]

    def revoke(self, key_id: str) -> None:
        """Revoke a key. The key making the request cannot revoke itself."""
        self._c._send(r.revoke_key(key_id))


class AsyncPixelVault:
    """Asyncio client with the same surface as :class:`PixelVault`."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        max_retries: int = 2,
        timeout: float = 60.0,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._cfg = _Config(api_key, base_url, max_retries, timeout)
        self._http = http_client or httpx.AsyncClient()
        self.images = _AsyncImages(self)
        self.exports = AsyncExports(self)
        self.videos = AsyncVideos(self)
        self.audio = AsyncAudioFiles(self)
        self.usage = _AsyncUsage(self)
        self.keys = _AsyncKeys(self)
        self.custom_domains = AsyncCustomDomains(self)
        self.presets = AsyncPresets(self)
        self.projects = AsyncProjects(self)
        self.media = AsyncMedia(self)
        self.collections = AsyncCollections(self)

    async def __aenter__(self) -> "AsyncPixelVault":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def _send(self, req: Request) -> Any:
        attempt = 0
        while True:
            try:
                res = await self._http.send(self._cfg.build(self._http, req))
            except httpx.HTTPError as exc:
                if attempt < self._cfg.max_retries and req.method in ("GET", "DELETE"):
                    await asyncio.sleep(backoff(attempt, None) or 0)
                    attempt += 1
                    continue
                raise network_error(exc) from exc
            if res.is_success:
                return _body(res, req.response_bytes)
            if attempt < self._cfg.max_retries and retryable(req.method, res.status_code):
                wait = backoff(attempt, res)
                if wait is not None:
                    await asyncio.sleep(wait)
                    attempt += 1
                    continue
            raise error_from(res)

    async def register(self, email: str, password: Optional[str] = None) -> JsonDict:
        return r.data(await self._send(r.register(email, password)))  # type: ignore[no-any-return]

    async def device_login_start(self, email: str) -> None:
        await self._send(r.device_start(email))

    async def device_login_complete(
        self,
        email: str,
        code: str,
        *,
        label: Optional[str] = None,
        replace_existing: Optional[bool] = None,
    ) -> DeviceLoginResult:
        return r.data(  # type: ignore[no-any-return]
            await self._send(r.device_complete(email, code, label, replace_existing))
        )


class _AsyncImages:
    def __init__(self, c: AsyncPixelVault) -> None:
        self._c = c

    async def upload(
        self,
        file: Optional[FileInput] = None,
        *,
        url: Optional[str] = None,
        filename: Optional[str] = None,
        content_type: Optional[str] = None,
        folder: Optional[str] = None,
        visibility: Optional[str] = None,
        sign_expires_in: Optional[int] = None,
        expires_in: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        describe: bool = False,
    ) -> Image:
        req = r.upload(
            file=file,
            url=url,
            filename=filename,
            content_type=content_type,
            folder=folder,
            visibility=visibility,
            sign_expires_in=sign_expires_in,
            expires_in=expires_in,
            metadata=metadata,
            describe=describe,
        )
        return r.data(await self._c._send(req))  # type: ignore[no-any-return]

    async def generate(
        self,
        prompt: str,
        *,
        model: Optional[str] = None,
        folder: Optional[str] = None,
        visibility: Optional[str] = None,
        expires_in: Optional[int] = None,
        sign_expires_in: Optional[int] = None,
    ) -> GeneratedImage:
        """Async :meth:`PixelVault.images.generate`; uses a timeout of at least 180 s."""
        req = r.generate(prompt, model, folder, visibility, expires_in, sign_expires_in)
        return r.data(await self._c._send(req))  # type: ignore[no-any-return]

    async def upload_batch(
        self, collection: Dict[str, Any], images: List[Dict[str, Any]]
    ) -> JsonDict:
        return r.data(await self._c._send(r.batch(collection, images)))  # type: ignore[no-any-return]

    async def list(
        self,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        q: Optional[str] = None,
    ) -> ImagePage:
        return r.page(
            await self._c._send(r.list_images(page, per_page, metadata, q)), page, per_page
        )

    async def list_all(
        self,
        per_page: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        q: Optional[str] = None,
    ) -> AsyncIterator[Image]:
        page_no = 1
        while True:
            result = await self.list(page_no, per_page, metadata, q)
            for image in result["data"]:
                yield image
            if not r.has_more(result, page_no):
                return
            page_no += 1

    async def wait_for_description(
        self, image_id: str, timeout: float = 40.0, interval: float = 2.0
    ) -> Optional[Dict[str, Any]]:
        deadline = time.monotonic() + timeout
        while True:
            desc = (await self.get(image_id)).get("description")
            if not desc or desc.get("status") != "pending" or time.monotonic() >= deadline:
                return desc
            await asyncio.sleep(interval)

    async def get(self, image_id: str) -> Image:
        return r.data(await self._c._send(r.get_image(image_id)))  # type: ignore[no-any-return]

    async def update_metadata(
        self, image_id: str, metadata: Optional[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        body = await self._c._send(r.update_metadata(image_id, metadata))
        return r.data(body).get("metadata")  # type: ignore[no-any-return]

    async def delete(self, image_id: str, delete_token: Optional[str] = None) -> None:
        """Delete an image. For a keyless (``anon_``) upload pass the
        ``delete_token`` its upload returned; no API key is needed then."""
        await self._c._send(r.delete_image(image_id, delete_token))

    async def sign_url(
        self,
        image_id: str,
        expires_in: Optional[int] = None,
        *,
        transforms: Optional[Mapping[str, Any]] = None,
    ) -> SignedUrl:
        return r.data(await self._c._send(r.sign_url(image_id, expires_in, transforms)))  # type: ignore[no-any-return]


class _AsyncUsage:
    def __init__(self, c: AsyncPixelVault) -> None:
        self._c = c

    async def get(self) -> Usage:
        return r.data(await self._c._send(r.get_usage()))  # type: ignore[no-any-return]


class _AsyncKeys:
    def __init__(self, c: AsyncPixelVault) -> None:
        self._c = c

    async def list(self) -> List[ApiKey]:
        return r.data(await self._c._send(r.list_keys()))  # type: ignore[no-any-return]

    async def create(
        self, label: Optional[str] = None, environment: Optional[str] = None
    ) -> CreatedKey:
        return r.data(await self._c._send(r.create_key(label, environment)))  # type: ignore[no-any-return]

    async def revoke(self, key_id: str) -> None:
        await self._c._send(r.revoke_key(key_id))


__all__ = ["PixelVault", "AsyncPixelVault", "PixelVaultError"]
