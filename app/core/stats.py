from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(slots=True)
class QueryStats:
    count: int = 0
    seconds: float = 0
    slowest: float = 0
    pool_seconds: float = 0

    def fields(self) -> dict[str, float]:
        return {
            "db_queries": self.count,
            "db_ms": round(self.seconds * 1000, 2),
            "db_pool_wait_ms": round(self.pool_seconds * 1000, 2),
            "db_slowest_query_ms": round(self.slowest * 1000, 2),
        }


query_stats = ContextVar[QueryStats | None]("query_stats", default=None)
