"""The misspecification study (scripts/simulate_misspecification.py, ADR-024):
its route profiles and true-time models, checked by hand, and a smoke run."""

import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts" / "simulate_misspecification.py"
)


@pytest.fixture(scope="module")
def sim() -> ModuleType:
    spec = importlib.util.spec_from_file_location("simulate_misspecification", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["simulate_misspecification"] = module
    spec.loader.exec_module(module)
    return module


def test_route_profiles_keep_the_shape(sim: ModuleType) -> None:
    rng = np.random.default_rng(1)
    for shape in (
        (10_000.0, 800.0, 800.0),
        (5_000.0, 1_500.0, 100.0),
        (15_000.0, 0.0, 0.0),
    ):
        route = sim.route_for(shape, rng)
        assert route.shape == pytest.approx(shape, rel=1e-9, abs=1e-6)
        assert all(h >= 0 for h, _ in route.sections)


def test_true_time_models_by_hand(sim: ModuleType) -> None:
    flat = sim.Route(((5000.0, 0.0),))
    # Tobler on the flat: 6 exp(-0.175) km/h.
    assert sim.tobler_s(flat) == pytest.approx(5000 / (6000 * math.exp(-0.175)) * 3600)
    # Naismith: 1 h per 5 km plus 1 h per 600 m of ascent.
    climb = sim.Route(((3000.0, 0.2),))  # 600 m up
    assert sim.naismith_s(sim.Route(((5000.0, 0.0), (3000.0, 0.2)))) == pytest.approx(
        (8000 / 5000 + 1) * 3600
    )
    # Langmuir: a 10 % descent (5.7 degrees) is 10 min per 300 m faster than
    # Naismith; a 30 % descent (16.7 degrees) 10 min per 300 m slower.
    gentle = sim.Route(((3000.0, -0.1),))  # 300 m down
    steep = sim.Route(((1000.0, -0.3),))  # 300 m down
    assert sim.langmuir_s(gentle) == pytest.approx(sim.naismith_s(gentle) - 600)
    assert sim.langmuir_s(steep) == pytest.approx(sim.naismith_s(steep) + 600)
    # Tobler: uphill slower than downhill at the same gradient, and the
    # fastest gradient is slightly downhill.
    down = sim.Route(((3000.0, -0.2),))
    assert sim.tobler_s(climb) > sim.tobler_s(down)
    assert sim.tobler_s(sim.Route(((5000.0, -0.05),))) < sim.tobler_s(flat)
    # Fatigue: unchanged up to 3 h of DIN time, slower beyond.
    short = sim.Route(((8000.0, 0.0),))  # 2 h at 4 km/h
    assert sim.fatigue_s(short) == pytest.approx(sim.din_s(short.shape))
    long = sim.Route(((20_000.0, 0.0),))  # 5 h: +10 %
    assert sim.fatigue_s(long) == pytest.approx(sim.din_s(long.shape) * 1.10)


def test_din_control_has_the_true_pseudo_values(sim: ModuleType) -> None:
    shapes = [
        (10_000.0, 700.0, 700.0),
        (14_000.0, 1_100.0, 1_100.0),
        (8_000.0, 300.0, 300.0),
    ]
    din = next(s for s in sim.SCENARIOS if s.name == "din")
    kh, kv = sim.pseudo_true(din, shapes, "+2 steep", seed=1)
    assert kh == pytest.approx(sim.PERSON, rel=0.01)
    assert kv == pytest.approx(sim.PERSON, rel=0.01)


def test_spearman(sim: ModuleType) -> None:
    assert sim.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert sim.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert sim.spearman([1, 1, 1], [1, 2, 3]) == 0.0
    # Ties get the average rank: [1, 2, 2, 3] -> ranks 0, 1.5, 1.5, 3.
    assert sim.spearman([1, 2, 2, 3], [1, 2, 2, 3]) == pytest.approx(1.0)
    assert sim.spearman([1, 2, 2, 3], [1, 3, 2, 4]) == pytest.approx(
        0.9486833, abs=1e-6
    )


def test_smoke_run(sim: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        sim.main(
            ["--invented", "--reps", "2", "--routes", "8", "--scenarios", "din,tobler"]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "== din" in out and "== tobler" in out and "invented" in out
