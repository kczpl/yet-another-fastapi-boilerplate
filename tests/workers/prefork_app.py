"""Test-only tasks for a dedicated Redis instance and a real prefork child."""

import asyncio
import os

from celery.signals import task_postrun
from redis import Redis
from sqlalchemy import text

from app.core.db import on_commit
from app.services.base import Service
from app.workers.celery import celery
from app.workers.runner import run_service

resume = asyncio.Event()


def _record(event: str) -> None:
    with Redis.from_url(os.environ["TEST_REDIS_URL"]) as broker:
        broker.rpush("probe", f"{os.getpid()} {event}")


@task_postrun.connect
def _finished(task, state, **kwargs):
    _record(f"{task.name} {state}")


async def _committed() -> None:
    _record("late commit")


class Interrupted(Service):
    async def call(self):
        await self.db.execute(text("SELECT 1"))
        on_commit(self.db, _committed)
        try:
            await resume.wait()
        finally:
            _record("closed")


class Next(Service):
    async def call(self):
        resume.set()
        await self.db.execute(text("SELECT 1"))


@celery.task(name="probe.interrupt", soft_time_limit=1, time_limit=10)
def interrupt():
    run_service(Interrupted)


@celery.task(name="probe.next", bind=True, soft_time_limit=5, time_limit=10, max_retries=1)
def follow_up(self):
    if not self.request.retries:
        raise self.retry(exc=TimeoutError(), countdown=0)
    run_service(Next)
