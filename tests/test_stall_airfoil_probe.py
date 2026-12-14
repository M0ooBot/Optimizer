import aerosandbox as asb
import numpy as np
import pytest

from planeopt import aero, stall_airfoil_probe


@pytest.fixture
def preparation():
    cache = stall_airfoil_probe._PreparationCache()
    if cache.versions != stall_airfoil_probe._VERIFIED_VERSIONS:
        pytest.skip("C1 exact comparison requires AeroSandbox 4.2.10 and NeuralFoil 0.3.3")
    return cache


def _assert_identical_polars(actual, expected):
    assert actual.keys() == expected.keys()
    for field in expected:
        got, want = np.asarray(actual[field]), np.asarray(expected[field])
        assert (got.shape, got.dtype, got.tobytes()) == (want.shape, want.dtype, want.tobytes()), field


def test_preparation_keys_and_transformed_polar_fields(preparation):
    coordinates = asb.Airfoil("naca2412").coordinates
    rotated = asb.Airfoil(coordinates=coordinates).rotate(.12).coordinates
    perturbed = coordinates.copy()
    perturbed[20, 1] += .001
    variants = [
        ("reference", coordinates), ("renamed", coordinates),
        ("reference", coordinates + [.11, -.07]), ("reference", rotated),
        ("reference", coordinates * 1.13), ("reference", perturbed),
        ("reference", coordinates.astype(np.float32)), ("reference", np.delete(coordinates, 10, axis=0)),
    ]
    operating_points = [
        dict(alpha=np.array([-13., 1., 12.]), Re=np.array([8e4, 1e5, 1.9e5]), mach=.04, model_size="medium"),
        dict(alpha=np.array([-2., 5.]), Re=1.4e5, mach=np.array([.1, .2]), model_size="small",
             n_crit=7, xtr_upper=.2, xtr_lower=.4, include_360_deg_effects=False,
             control_surfaces=[asb.ControlSurface(deflection=-6, hinge_point=.7)]),
    ]
    for miss, (name, points) in enumerate(variants, start=1):
        for inputs in operating_points:
            foil = asb.Airfoil(name, coordinates=points.copy())
            _assert_identical_polars(preparation.evaluate(foil, **inputs), foil.get_aero_from_neuralfoil(**inputs))
            assert len(preparation.prepared) == miss
    assert preparation.hits == len(variants)
    assert preparation.stock_calls == 0
    assert not stall_airfoil_probe._PreparationCache().prepared


def test_custom_or_unverified_calls_use_whole_stock_polar(preparation):
    class CustomFoil(asb.Airfoil):
        def get_aero_from_neuralfoil(self, **inputs):
            return inputs

    class CustomControl(asb.ControlSurface):
        pass

    custom_foil = CustomFoil("naca2412")
    stock_foil = asb.Airfoil("naca2412")
    ordinary_inputs = dict(alpha=4., Re=9e4, mach=.09, model_size="medium")
    assert preparation.evaluate(custom_foil, **ordinary_inputs) == dict(ordinary_inputs, control_surfaces=None)
    for surface in (CustomControl(deflection=4),
                    asb.ControlSurface(deflection=4, analysis_specific_options={asb.LiftingLine: {"test": True}})):
        inputs = dict(ordinary_inputs, control_surfaces=[surface])
        _assert_identical_polars(preparation.evaluate(stock_foil, **inputs), stock_foil.get_aero_from_neuralfoil(**inputs))

    preparation.versions = ("4.3.0", "0.3.3")
    _assert_identical_polars(preparation.evaluate(stock_foil, **ordinary_inputs),
                             stock_foil.get_aero_from_neuralfoil(**ordinary_inputs))
    assert preparation.stock_calls == 4
    assert not preparation.prepared


def _airplane(washout=2.0):
    foil = asb.Airfoil("sd7037")
    wing = asb.Wing(name="wing", symmetric=True, xsecs=[
        asb.WingXSec(chord=.30, airfoil=foil, control_surfaces=[asb.ControlSurface(name="elevon", symmetric=False)]),
        asb.WingXSec(xyz_le=[.04, .65, .03], chord=.24, airfoil=foil),
        asb.WingXSec(xyz_le=[.08, 1., .03], chord=.20, twist=washout, airfoil=asb.Airfoil("naca2412")),
    ])
    return asb.Airplane(wings=[wing])


def _loading_arrays(loading):
    arrays = [loading.locations, loading.aircraft_cl]
    for sample in loading.samples:
        arrays.extend([sample.normals, sample.chords, sample.mach, sample.freestream, sample.freestream_direction,
                       sample.forward_directions, sample.bound_legs, sample.strengths, sample.areas])
        arrays.extend(foil.coordinates for foil in sample.foils)
    return [(a.shape, a.dtype, a.tobytes()) for a in map(np.asarray, arrays)]


def test_opt_in_finish_is_identical_with_asymmetric_controls(preparation, monkeypatch):
    airplane = _airplane()
    options = dict(spanwise_resolution=2, control_deflections={"elevon": 3.})
    prepared_loads = []
    original_prepare = aero._prepare_stall_loading

    def track_loading(*args, **kwargs):
        loading = original_prepare(*args, **kwargs)
        prepared_loads.append(loading)
        return loading

    monkeypatch.setattr(aero, "_prepare_stall_loading", track_loading)
    expected = aero.critical_stall_speed(airplane, 12., **options)
    first = stall_airfoil_probe.probe_stall_airfoil_preparation(airplane, 12., **options)
    second = stall_airfoil_probe.probe_stall_airfoil_preparation(airplane, 12., **options)
    assert first[0] == expected
    assert first == second
    assert len(prepared_loads) == 3
    expected_arrays = _loading_arrays(prepared_loads[0])
    assert all(_loading_arrays(loading) == expected_arrays for loading in prepared_loads[1:])
    assert first[1]["preparations"] > 0
    assert first[1]["hits"] > first[1]["preparations"]
    assert first[1]["stock_calls"] == 0


def test_opt_in_finish_preserves_attached_flow_refusal(preparation):
    airplane = _airplane(washout=35.)
    with pytest.raises(ValueError, match="attached-flow") as stock:
        aero.critical_stall_speed(airplane, 12., spanwise_resolution=2)
    with pytest.raises(ValueError) as trial:
        stall_airfoil_probe.probe_stall_airfoil_preparation(airplane, 12., spanwise_resolution=2)
    assert str(trial.value) == str(stock.value)


def test_failed_preparation_does_not_cache_or_retry(preparation):
    foil = asb.Airfoil(coordinates=np.zeros((8, 2)))
    with np.errstate(divide="raise", invalid="raise"):
        with pytest.raises(FloatingPointError) as stock:
            foil.get_aero_from_neuralfoil(alpha=2, Re=1e5)
        with pytest.raises(FloatingPointError) as trial:
            preparation.evaluate(foil, alpha=2, Re=1e5)
    assert str(trial.value) == str(stock.value)
    assert preparation.stock_calls == 0
    assert not preparation.prepared
