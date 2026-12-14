"""Regression checks for the study's strip and geometry adapters."""

import numpy as np
import pytest

from common import control_geometry, force_metrics, mirror, panel_overlap, span_nodes, wind_vectors
from flow5_probe import prepare
from reduce_flow5 import wing_edges


def test_conservative_strips_and_symmetry():
    edges = [[-0.50, -0.10], [-0.10, 0], [0, 0.10], [0.50, 0.10]]
    lift = [2.0, 1.0, 1.0, 2.0]
    assert panel_overlap(edges, lift, -0.15, 0.15) == pytest.approx(2.5)
    assert panel_overlap(edges, lift, -0.5, 0.5) == pytest.approx(6.0)
    summary = force_metrics(edges, lift, 6.0)
    assert summary["center_150_share"] == pytest.approx(2.5/6)
    assert summary["mirror_error_n"] == pytest.approx(0.0)
    assert summary["closure_n"] == 0.0
    lift = [2.0, 1.0, -1.0, -2.0]
    assert force_metrics(edges, lift, 0.0)["center_150_share"] is None


def test_rectangular_control_pose():
    geometry = control_geometry()
    assert geometry.area == 0.25
    assert geometry.span == 1.0
    assert geometry.planform == 0.25
    assert geometry.span**2/geometry.area == 4
    nodes = span_nodes(geometry, 8)
    le, te, profiles = geometry.sample(nodes)
    assert len(profiles) == 9
    le, te = mirror(le), mirror(te)
    assert le[:, 1] == pytest.approx(np.linspace(-0.5, 0.5, 17))
    assert (te-le)[:, 0] == pytest.approx(np.full(17, 0.25))
    drag, lift = wind_vectors(4.0)
    assert np.dot(drag, lift) == pytest.approx(0.0)
    assert lift[0] < 0 < lift[2]


def test_flow5_one_variant_and_physical_strip_bounds(tmp_path):
    geometry = control_geometry()
    folder = tmp_path/"valid"
    prepare(geometry, folder, 28, 8, ["thin-inviscid"], False, 9.649, (0.,)*3, [0, 8, 2])
    edges, arc, x, z, chord, twist = wing_edges(folder/"plane.xml")
    assert edges.shape == (56, 2)
    assert edges[:, 0] == pytest.approx(np.linspace(-0.5, 0.5, 57)[:-1])
    assert edges[:, 1] == pytest.approx(np.linspace(-0.5, 0.5, 57)[1:])
    assert arc == pytest.approx(edges.mean(axis=1))
    assert x == pytest.approx(np.full(56, 0.0625))
    assert chord == pytest.approx(np.full(56, 0.25))
    assert z == pytest.approx(np.zeros(56))
    assert twist == pytest.approx(np.zeros(56))
    with pytest.raises(ValueError, match="one polar"):
        prepare(geometry, tmp_path/"bad", 28, 8, ["thin-inviscid", "thick-inviscid"],
                False, 9.649, (0.,)*3, [0, 8, 2])
