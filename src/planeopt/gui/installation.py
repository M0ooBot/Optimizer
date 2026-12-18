"""Read and display the propulsion installation recorded in a mission result."""

from math import isfinite

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .runindex import mapping


def _number(value):
    try:
        if type(value) in (int, float) and isfinite(value):
            return float(value)
    except OverflowError:
        pass
    return None


def _meters_to_mm(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return ()
    numbers = tuple(map(_number, value))
    if any(number is None or not isfinite(number * 1000) for number in numbers):
        return ()
    if length == 2 and numbers[0] > numbers[1]:
        return ()
    return tuple(number * 1000 for number in numbers)


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _coordinate(values):
    return "(" + ", ".join(f"{value:.1f}" for value in values) + ") mm" if values else "Unavailable"


def _interval(values):
    if not values:
        return "Unavailable"
    if values[0] == values[1]:
        return f"{values[0]:.1f} mm"
    return f"{values[0]:.1f}–{values[1]:.1f} mm"


class _AxialProjection(QWidget):
    """Draw saved stations and intervals to scale along a common x axis."""

    def __init__(self, rows, limits):
        super().__init__()
        self._rows = rows
        self._limits = limits
        self.setFixedHeight(26 + len(rows) * 23)
        self.setAccessibleName("Axial projection of the saved installation")

    def paintEvent(self, event):  # noqa: N802 — Qt's spelling
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#20242c"))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0, 0, -1, -1), 7, 7)

        metrics = painter.fontMetrics()
        left = max(metrics.horizontalAdvance(name) for name, *_ in self._rows) + 26
        right = self.width() - 18
        if right - left < 30:
            painter.end()
            return
        low, high = self._limits

        def x(value):
            return left + (value - low) / (high - low) * (right - left)

        for index, (name, interval, station, color) in enumerate(self._rows):
            y = 16 + index * 23
            painter.setPen(QColor("#d4d9e3"))
            painter.drawText(QPointF(12, y + metrics.ascent() / 2 - 1), name)
            painter.setPen(QColor("#414852"))
            painter.drawLine(QPointF(left, y), QPointF(right, y))
            painter.setPen(QPen(QColor(color), 4, Qt.SolidLine, Qt.RoundCap))
            if interval:
                start, stop = map(x, interval)
                if start == stop:
                    painter.drawLine(QPointF(start, y - 4), QPointF(start, y + 4))
                else:
                    painter.drawLine(QPointF(start, y), QPointF(stop, y))
            if station:
                painter.setPen(QPen(QColor("#e9eff9"), 1.5))
                painter.setBrush(QColor(color))
                painter.drawEllipse(QPointF(x(station[0]), y), 4, 4)

        axis = QRectF(left, self.height() - 25, right - left, 22)
        painter.setPen(QColor("#b6c0cf"))
        painter.drawText(axis, Qt.AlignLeft | Qt.AlignVCenter, f"{low:.1f}")
        painter.drawText(axis, Qt.AlignRight | Qt.AlignVCenter, f"{high:.1f}")
        if axis.width() > 145:
            painter.drawText(axis, Qt.AlignCenter, "x (mm)")
        painter.end()


def saved_installation_view(saved):
    """Build the section from recorded evidence, or omit it if no geometry was saved."""
    document = mapping(saved)
    mission = mapping(document.get("mission_result", document))
    solver = mapping(mapping(mission.get("identity_data")).get("solver"))
    installation = mapping(solver.get("installation"))
    motor = mapping(installation.get("motor"))
    disc = mapping(installation.get("propeller_disc"))
    screen = mapping(installation.get("interference"))
    cutout = mapping(installation.get("cutout"))

    motor_station = _meters_to_mm(motor.get("station_xyz_m"), 3)
    thrust_point = _meters_to_mm(motor.get("thrust_point_xyz_m"), 3)
    disc_station = _meters_to_mm(disc.get("station_xyz_m"), 3)
    motor_bounds = _meters_to_mm(motor.get("envelope_x_bounds_m"), 2)
    disc_bounds = _meters_to_mm(disc.get("sweep_x_bounds_m"), 2)
    chord_bounds = _meters_to_mm(screen.get("root_chord_x_bounds_m"), 2)
    rows = [
        ("Root chord", chord_bounds, (), "#92a3ba"),
        ("Motor", motor_bounds, motor_station, "#f0c469"),
        ("Thrust point", (), thrust_point, "#8ab4f8"),
        ("Propeller disc", disc_bounds, disc_station, "#6ad5c7"),
    ]
    extents = [value for _, bounds, point, _ in rows for value in (*bounds, *point[:1])]
    if not extents:
        return None

    view = QWidget()
    view.setObjectName("savedInstallation")
    layout = QVBoxLayout(view)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)

    def line(text, *, subdued=False):
        label = QLabel(text)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if subdued:
            label.setStyleSheet("color:#9a9aa0; font-size:11px;")
        layout.addWidget(label)

    revision = _text(solver.get("revision")).upper()
    model = {"uncut": "Uncut wing model"}.get(_text(installation.get("model")))
    context = " · ".join(filter(None, (revision, model, "Saved axial projection")))
    line(context, subdued=True)
    low, high = min(extents), max(extents)
    if high > low and isfinite(high - low):
        layout.addWidget(_AxialProjection(rows, (low, high)))
    frame = _text(installation.get("frame")).removeprefix("geometry: ")
    line("Stations (x, y, z)" + (f" · {frame}" if frame else ""), subdued=True)
    for name, point in (("Motor station", motor_station), ("Thrust point", thrust_point),
                        ("Disc station", disc_station)):
        line(f"{name}  {_coordinate(point)}")

    diameter = _number(disc.get("diameter_mm"))
    basis = _text(disc.get("geometry_basis"))
    if diameter is not None and diameter > 0:
        line(f"Disc diameter  {diameter:g} mm" + (f" · {basis}" if basis else ""))
    line(f"Axial bounds · Root chord {_interval(chord_bounds)} · "
         f"Motor envelope {_interval(motor_bounds)} · Disc sweep {_interval(disc_bounds)}")

    outcomes = {
        "possible_overlap": "possible overlap",
        "separate_at_root_chord": "separate at root chord",
        "unresolved": "unresolved",
    }
    if screen:
        motor_screen = outcomes.get(_text(screen.get("motor")), "unavailable")
        disc_screen = outcomes.get(_text(screen.get("disc")), "unavailable")
        line(f"Root-chord interference screen · Motor {motor_screen} · Disc {disc_screen}")
    if _text(cutout.get("state")) == "unresolved":
        line("Motor relief and propeller cutout are unresolved.")
        if relief := _text(cutout.get("motor_relief")):
            line(f"Motor relief · {relief}")
    clearance = _number(cutout.get("required_disc_clearance_mm"))
    checks = []
    if clearance is not None and clearance > 0:
        checks.append(f"Verify {clearance:g} mm disc clearance in final CAD after cutting")
    checks.extend(f"{check} open" for check in ("W9", "W10") if installation.get(check) == "open")
    if checks:
        line(" · ".join(checks))
    return view
