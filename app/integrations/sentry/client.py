# from importlib.util import find_spec

# import sentry_sdk

# from app.core.config import settings


# def _drop_messages(event, _hint):
#     # An exception message can contain user input, model output or the values of a failed SQL statement.
#     for error in event.get("exception", {}).get("values", []):
#         error.pop("value", None)
#     return event


# def init_sentry() -> None:
#     if settings.is_development or not settings.SENTRY_DSN:
#         return
#     integrations = []
#     if find_spec("celery"):
#         from sentry_sdk.integrations.celery import CeleryIntegration

#         # Report missed beat runs. The SDK starts the other integrations on its own.
#         integrations.append(CeleryIntegration(monitor_beat_tasks=True))
#     sentry_sdk.init(
#         dsn=settings.SENTRY_DSN,
#         environment=settings.ENVIRONMENT,
#         release=settings.SENTRY_RELEASE or f"backend@{settings.VERSION}",
#         traces_sample_rate=0.1,
#         before_send=_drop_messages,
#         integrations=integrations,
#         # By default the SDK sends headers, bodies, prompts, query values and local variables.
#         data_collection={
#             "user_info": False,
#             "cookies": {"mode": "off"},
#             "http_headers": {"request": {"mode": "off"}},
#             "url_query_params": {"mode": "off"},
#             "http_bodies": [],
#             "gen_ai": {"inputs": False, "outputs": False},
#             "mcp": {"inputs": False, "outputs": False},
#             "database_query_data": False,
#             "queues": False,
#             "stack_frame_variables": False,
#         },
#     )
