from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.api.deps import ERROR_RESPONSES

router = APIRouter(tags=["download"])


@router.get(
    "/download/{conversion_id}",
    response_class=FileResponse,
    responses={404: ERROR_RESPONSES[422], 410: {"description": "Expired or already downloaded"}},
)
async def download(conversion_id: str, request: Request) -> FileResponse:
    """Download a finished conversion.

    The reference is an unguessable 256-bit token. Results are removed after they are
    downloaded (unless the operator disabled that) and always when they expire.
    """
    store = request.app.state.store
    job = store.get(conversion_id)
    cleanup = BackgroundTask(store.discard, conversion_id) if request.app.state.settings.delete_after_download else None
    return FileResponse(
        job.output_path,
        media_type=job.media_type,
        filename=job.filename,  # sent as an attachment with a sanitised name
        background=cleanup,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )
