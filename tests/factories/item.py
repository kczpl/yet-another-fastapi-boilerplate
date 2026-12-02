from factory.declarations import Sequence

from app.features.items.models import Item
from tests.factories.base import BaseFactory


class ItemFactory(BaseFactory[Item]):
    # Only fields without a model default; id / status / timestamps come from the
    # model and are loaded back by BaseFactory.create() after the flush.
    class Meta:
        model = Item

    name = Sequence(lambda n: f"Item {n}")
    description = "An example item."
