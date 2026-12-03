from fastapi import APIRouter

from app.api.routes import ai, data, documents, downloads, health, images, pdf, tools

api_router = APIRouter()
for module in (health, tools, downloads, images, documents, pdf, data):
    api_router.include_router(module.router)
api_router.include_router(pdf.inspect_router)
api_router.include_router(data.inspect_router)
api_router.include_router(ai.router)
api_router.include_router(ai.share_router)
