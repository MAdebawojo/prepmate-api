import asyncio
from supabase import create_client
from app.core.config import settings

_client = create_client(settings.supabase_url, settings.supabase_secret_key)

async def upload_file(bucket: str, path: str, data: bytes, content_type: str) -> None:
    def _upload():
        _client.storage.from_(bucket).upload(path, data, {"content-type": content_type})
    await asyncio.to_thread(_upload)

async def signed_url(bucket: str, path: str, seconds: int = 60) -> str:
    def _sign():
        return _client.storage.from_(bucket).create_signed_url(path, seconds)
    result = await asyncio.to_thread(_sign)
    return result["signedURL"]   # check the key name in the version you install

async def delete_files(bucket: str, paths: list[str]) -> None:
    await asyncio.to_thread(lambda: _client.storage.from_(bucket).remove(paths))