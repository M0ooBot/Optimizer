"""Sample the adapted half-surface against a WingBuilder STEP skin in its native frame."""

from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context

import numpy as np

from .mvp_runtime import MEMORY_ADVICE, infrastructure_failure, watch_parent


def load_step_skin(step):
    import cadquery as cq

    shape = cq.importers.importStep(str(step)).val()
    skin = cq.Compound.makeCompound([face for face in shape.Faces() if face.geomType() != "PLANE"])
    if not skin.Faces() or not shape.isValid():
        raise ValueError(f"Expected valid curved STEP skin in {step}")
    return skin


def init_distance_worker(step):
    global worker_skin
    watch_parent()
    worker_skin = load_step_skin(step)


def distances_to_skin(ring, skin=None):
    import cadquery as cq
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape

    if skin is None:
        skin = worker_skin
    worst = 0.0
    for point in ring:
        vertex = cq.Vertex.makeVertex(*point)
        distance = BRepExtrema_DistShapeShape(vertex.wrapped, skin.wrapped)
        if not distance.IsDone():
            raise RuntimeError("STEP distance query failed")
        worst = max(worst, distance.Value())
    return worst


def mesh_discrepancy(wing, sections, stations, step, chord_points, subdivisions, workers):
    """Sample the analysis outer skin and query the nearest STEP skin."""
    points, _ = wing.mesh_body(
        chordwise_resolution=chord_points - 1, mesh_tips=False,
        mesh_trailing_edge=False, mesh_symmetric=False,
    )
    points = points.reshape(-1, len(sections), 3).transpose(1, 0, 2)
    native = 1000 * np.stack((-points[..., 1], points[..., 2], -points[..., 0]), axis=-1)
    source = np.array([
        section.skin_mm(xsec.airfoil.repanel(n_points_per_side=chord_points).coordinates)
        for section, xsec in zip(sections, wing.xsecs, strict=True)
    ])
    placement = np.linalg.norm(native - source, axis=-1)
    subdivision_index = np.linspace(0, len(stations) - 1, (len(stations) - 1) * subdivisions + 1)
    left = subdivision_index.astype(int).clip(max=len(stations) - 2)
    fraction = subdivision_index - left
    rings = native[left] + fraction[:, None, None] * (native[left + 1] - native[left])
    guide = np.interp(subdivision_index, np.arange(len(stations)), stations)
    if workers == 1:
        skin = load_step_skin(step)
        distances = [distances_to_skin(ring, skin) for ring in rings]
    else:
        # Report missing CAD support or an invalid STEP in the caller. An import
        # exception in a child initializer would surface only as BrokenProcessPool.
        from OCP.BRepExtrema import BRepExtrema_DistShapeShape  # noqa: F401
        load_step_skin(step)
        try:
            with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn"),
                                     initializer=init_distance_worker, initargs=(step,)) as pool:
                distances = list(pool.map(distances_to_skin, rings))
        except BrokenProcessPool as error:
            raise infrastructure_failure(f"A STEP distance worker ended abruptly. {MEMORY_ADVICE}") from error
    worst = int(np.argmax(distances))
    return dict(
        max_skin_distance_mm=distances[worst], guide_station_mm=float(guide[worst]),
        points=rings.shape[0] * rings.shape[1],
        max_corresponding_rib_placement_error_mm=float(placement.max()),
    )
