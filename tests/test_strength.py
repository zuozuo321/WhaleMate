import pytest

from core.emotion import step
from core.strength import decay, factors, initial, layer


def test_formula():
    assert initial(0.8, 0.5, 0.6, 0.8) == 67
    assert decay(67, 45, 0) == decay(67, 0, 450) == 33.5
    assert decay(67, 45, 450) == 16.75
    assert decay(67, -10, -1) == 67
    assert decay(decay(67, 20, 200), 25, 250) == pytest.approx(16.75)
    assert factors(step({}, "今天天气多云", 0), 0, 3)["E"] == 0


def test_boundaries():
    assert [layer(x) for x in [24.99, 25, 84.99, 85]] == ["归档", "活跃", "活跃", "永久"]
    assert layer(31.99, "归档") == "归档" and layer(32, "归档") == "活跃"
    assert layer(99, lock="撤销") == "活跃" and layer(1, lock="自动") == "永久"
    assert layer(99, trusted=False) == "活跃"
