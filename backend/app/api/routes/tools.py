from fastapi import APIRouter, Request

from app.schemas.tools import ToolsResponse
from app.services.tool_registry import build_tools

router = APIRouter(tags=["system"])


@router.get("/tools", response_model=ToolsResponse)
async def list_tools(request: Request) -> ToolsResponse:
    """The implemented tools, their accepted file types and options, and whether each is usable here."""
    settings = request.app.state.settings
    return ToolsResponse(
        tools=build_tools(settings),
        max_upload_bytes=settings.max_upload_bytes,
        result_ttl_minutes=settings.result_ttl_minutes,
        delete_after_download=settings.delete_after_download,
    )
