import pytest

pytest.importorskip("celery")

from celery.exceptions import QueueNotFound

from app.workers.celery import celery
from app.workers.queues import QUEUE_DEFAULT, QUEUE_HEAVY


@pytest.mark.parametrize(
    ("task", "queue_name"),
    [("tasks.heartbeat_default", QUEUE_DEFAULT), ("tasks.heartbeat_heavy", QUEUE_HEAVY), ("unknown", QUEUE_DEFAULT)],
)
def test_task_is_published_to_its_queue(task: str, queue_name: str):
    # Real Kombu serialization/routing through an in-memory broker; no worker or Redis.
    celery.loader.import_default_modules()
    with celery.connection_for_write("memory://") as connection:
        with connection.Producer() as producer:
            celery.send_task(task, producer=producer)
        with connection.SimpleQueue(queue_name) as queue:
            message = queue.get(block=False)
            try:
                assert message.headers["task"] == task
                assert message.properties["delivery_mode"] == 2
                assert message.content_type == "application/json"
            finally:
                message.ack()


def test_misspelled_queue_is_rejected_before_publishing():
    with pytest.raises(QueueNotFound):
        celery.amqp.router.route({"queue": "heavi"}, "tasks.summarize_item")
