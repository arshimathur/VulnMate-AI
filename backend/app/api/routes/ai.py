from fastapi import APIRouter

from app.ai.factory import get_ai_provider
from app.schemas.chat import AIStatusResponse

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=AIStatusResponse)
def ai_status() -> AIStatusResponse:
    metadata = get_ai_provider().metadata
    return AIStatusResponse(
        provider=metadata.provider, model=metadata.model, simulated=metadata.simulated, ready=True
    )
