from fastapi import APIRouter

from app.ai.factory import provider_status
from app.schemas.chat import AIStatusResponse

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=AIStatusResponse)
def ai_status() -> AIStatusResponse:
    metadata, ready = provider_status()
    return AIStatusResponse(
        provider=metadata.provider, model=metadata.model, simulated=metadata.simulated, ready=ready
    )
