from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.core.exceptions import raise_not_found
from app.core.responses import APIResponse, ErrorResponse
from app.features.example.schemas import TaskInput, TaskListParams
from app.features.example.services import tasks

router = APIRouter(responses={503: {"model": ErrorResponse}})


@router.post("/tasks", status_code=201, response_model=APIResponse[UUID])
def create(body: TaskInput) -> APIResponse[UUID]:
    return APIResponse(data=tasks.create(body.title))


@router.get("/tasks", status_code=200, response_model=APIResponse[list[str]])
def list_titles(params: Annotated[TaskListParams, Query()]) -> APIResponse[list[str]]:
    return APIResponse(data=tasks.list_titles(params.limit))


@router.get("/tasks/{task_id}", status_code=200, response_model=APIResponse[str])
def get(task_id: UUID) -> APIResponse[str]:
    title = tasks.get(task_id)
    if title is None:
        raise_not_found("not_found")
    return APIResponse(data=title)
