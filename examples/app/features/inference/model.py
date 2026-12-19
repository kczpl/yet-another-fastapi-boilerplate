from collections.abc import Callable
from importlib import import_module
from math import exp, sumprod

type Features = tuple[float, float]
type Model = Callable[[Features], float]
WEIGHTS = (2.0, -1.0)


def load_model(device: str) -> Model:
    if device == "cpu":
        return lambda features: 1 / (1 + exp(-sumprod(features, WEIGHTS)))
    if device != "cuda":
        raise ValueError("Set INFERENCE_DEVICE to cpu or cuda")

    torch = import_module("torch")
    weights = torch.tensor(WEIGHTS, device=device)

    def predict(features: Features) -> float:
        values = torch.tensor(features, device=device)
        return torch.dot(weights, values).sigmoid().item()

    return predict
