"""Shared dry-air properties for flight and propulsion calculations."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import aerosandbox as asb


@dataclass(frozen=True)
class Atmosphere:
    """Dry air specified by ISA density altitude or actual pressure and temperature."""

    density_altitude_m: float | None = None
    pressure_pa: float | None = None
    temperature_k: float | None = None

    def __post_init__(self):
        altitude = self.density_altitude_m
        pressure, temperature = self.pressure_pa, self.temperature_k
        if pressure is None and temperature is None:
            altitude = 0.0 if altitude is None else altitude
            if not math.isfinite(altitude):
                raise ValueError("density altitude must be finite")
            if altitude == 0.0:
                # Published ISA sea-level values. MissionSpec's default can be
                # constructed by lightweight clients without importing a solver.
                pressure, temperature = 101325.0, 288.15
            else:
                import aerosandbox as asb

                isa = asb.Atmosphere(altitude=altitude, method="isa")
                pressure, temperature = float(isa.pressure()), float(isa.temperature())
            object.__setattr__(self, "density_altitude_m", altitude)
            object.__setattr__(self, "pressure_pa", pressure)
            object.__setattr__(self, "temperature_k", temperature)
        elif altitude is not None:
            raise ValueError("use density altitude or pressure and temperature")
        if any(v is None or not math.isfinite(v) or v <= 0
               for v in (self.pressure_pa, self.temperature_k)):
            raise ValueError("pressure and absolute temperature must both be finite and positive")

    @classmethod
    def from_density_altitude(cls, density_altitude_m: float) -> Atmosphere:
        return cls(density_altitude_m=density_altitude_m)

    @classmethod
    def from_pressure_temperature(cls, pressure_pa: float, temperature_k: float) -> Atmosphere:
        return cls(pressure_pa=pressure_pa, temperature_k=temperature_k)

    @classmethod
    def from_provenance(cls, data: dict | None) -> Atmosphere:
        """Recover the state from a run or frame; older artifacts used sea level."""
        if data is None:
            return STANDARD_ATMOSPHERE
        return cls.from_pressure_temperature(data["pressure_pa"], data["temperature_k"])

    def with_density(self, rho: float | None) -> Atmosphere:
        """Interpret a legacy explicit density as a pressure change at fixed temperature."""
        if rho is None:
            return self
        return self.from_pressure_temperature(self.pressure_pa * rho / self.rho, self.temperature_k)

    def asb(self) -> asb.Atmosphere:
        import aerosandbox as asb

        if self.density_altitude_m is not None:
            return asb.Atmosphere(altitude=self.density_altitude_m, method="isa")

        class FixedAtmosphere(asb.Atmosphere):
            """A scalar measured state, broadcast over all operating points."""

            def pressure(inner) -> float:
                return self.pressure_pa

            def temperature(inner) -> float:
                return self.temperature_k

            def __getitem__(inner, index):
                return inner

        atmosphere = FixedAtmosphere(method="isa")
        atmosphere.altitude = atmosphere.density_altitude()
        return atmosphere

    @cached_property
    def rho(self) -> float:
        return float(self.asb().density())

    @cached_property
    def mu(self) -> float:
        return float(self.asb().dynamic_viscosity())

    def reynolds(self, velocity, length):
        return (self.rho / self.mu) * velocity * length

    def provenance(self) -> dict:
        return {
            "input": ("density_altitude" if self.density_altitude_m is not None
                      else "pressure_temperature"),
            "density_altitude_m": self.density_altitude_m,
            "pressure_pa": self.pressure_pa,
            "temperature_k": self.temperature_k,
            "density_kg_m3": self.rho,
            "dynamic_viscosity_pa_s": self.mu,
        }


STANDARD_ATMOSPHERE = Atmosphere.from_density_altitude(0.0)
