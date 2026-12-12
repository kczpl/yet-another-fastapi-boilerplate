from uuid import UUID, uuid7

from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from tests.factories.base import BaseFactory


# Keep the temporary table out of the application metadata and Alembic.
class _TestBase(DeclarativeBase):
    pass


class Probe(_TestBase):
    __tablename__ = "transaction_probe"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    name: Mapped[str]


class ProbeFactory(BaseFactory[Probe]):
    class Meta:
        model = Probe

    name = "Valid"
