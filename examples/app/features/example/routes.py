from fastapi import APIRouter

from app.core.responses import APIResponse
from app.features.example.schemas import TextInput
from app.features.example.services.count import count_words

router = APIRouter()


@router.post("/words", status_code=200, response_model=APIResponse[int])
async def words(body: TextInput) -> APIResponse[int]:
    return APIResponse(data=count_words(body.text))
