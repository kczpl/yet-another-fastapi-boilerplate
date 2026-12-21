from typing import TYPE_CHECKING, Any

import factory
from factory.alchemy import SQLAlchemyModelFactory

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


class SQLAlchemyFactoryOptions(factory.base.FactoryOptions):
    sqlalchemy_session: AsyncSession | None


class BaseFactory[T](SQLAlchemyModelFactory):
    class Meta:
        abstract = True
        sqlalchemy_session_persistence = None  # persistence handled manually below

    _meta: SQLAlchemyFactoryOptions

    @classmethod
    async def create(cls, **kwargs: Any) -> T:
        session = cls._meta.sqlalchemy_session
        if session is None:
            raise RuntimeError(f"{cls.__name__}._meta.sqlalchemy_session is not set")

        instance = cls.build(**kwargs)
        session.add(instance)
        # Commit the setup: a rollback in the code under test keeps it, and only the writes of
        # that code stay open for the transaction guard. The test teardown removes the rows.
        await session.commit()
        # Open the next savepoint now, so that a query budget does not count it.
        await session.connection()
        return instance
