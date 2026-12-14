"""Regenerate the B19 M0 mission from verified, unpacked Study 2 inputs.

Run in the pinned Study 2 Python environment with PYTHONPATH=src.
Pass the unpacked directory, pinned baseline manifest, and output JSON.
"""

import hashlib
import json
from pathlib import Path
import sys

import openpyxl

from planeopt.atmosphere import Atmosphere

root = Path(sys.argv[1])
manifest = Path(sys.argv[2])
m = json.loads(manifest.read_bytes())
result_path = root / 'result.json'
result = json.loads(result_path.read_bytes())
cg = result['cg_screen']
domain = cg['installed_domain']
workbook_path = root / 'inputs/designs/flying-wing-1/workbook.xlsx'
workbook = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)
packs = {r[0]: r[3] for r in workbook['Mass cases'].values if r[1] == 'battery'}
if packs != {"pack_forward": .08, "pack_aft": .105}:
    raise ValueError("workbook battery stations do not match the frozen B19 fixture")
parts = list(workbook['Parts'].values)
rows = {r[0]: dict(zip(parts[0], r)) for r in parts[2:]}
motor, prop = rows['motor'], rows['prop']
def xyz(row, prefix):
    return [row[f"{prefix}_{axis}"] for axis in "xyz"]

grid = [f"grid-{row['grid_index']}" for row in cg['grid']]
warm_air = m['issue_baseline']['atmosphere']
cold_air = Atmosphere.from_pressure_temperature(warm_air['pressure_pa'], 273.15).provenance()

def context(day, level, air):
    a, b = domain['mass_tracks'][level]
    x0, y0, z0 = a['cg_xyz_m']
    x1, y1, z1 = b['cg_xyz_m']
    pack0, pack1 = packs[a['case']], packs[b['case']]
    placements = [
        {'id': s['case'], 'cg_xyz_m': s['cg_xyz_m'], 'mass_kg': s['mass_kg'],
         'battery_x_m': packs[s['case']]} for s in (a, b)
    ]
    for name, row in zip(grid, cg['grid'], strict=True):
        x = row['cg_xyz_m'][0]
        f = (x - x0) / (x1 - x0)
        vector = row['cg_xyz_m'] if level == 'expected' else [x, y0 + f * (y1 - y0), z0 + f * (z1 - z0)]
        placements.append({'id': name, 'cg_xyz_m': vector, 'mass_kg': a['mass_kg'],
                           'battery_x_m': pack0 if f == 0 else pack0 + f * (pack1 - pack0)})
    return {'id': f'{day}-{level}', 'mass_case': level, 'atmosphere': {'day': day, **air},
            'placements': placements}

source = 'FW_ROUTINE_EXECUTION.md first integration benchmark'
def point(v, rationale):
    return {'speed_m_s': v, 'source': source, 'rationale': rationale}
fixture = {
    'schema': 'fw-mission-v1', 'id': 'B19-FW1-B', 'revision': result['revision'],
    'source_hashes': {'archive_result': hashlib.sha256(result_path.read_bytes()).hexdigest(),
                      'workbook': hashlib.sha256(workbook_path.read_bytes()).hexdigest(),
                      'study_manifest': hashlib.sha256(manifest.read_bytes()).hexdigest()},
    'installation': {'geometry': 'uncut', 'mass_model': 'uncut',
                      'motor_catalog_id': motor['catalog_id'], 'motor_xyz_m': xyz(motor, 'station'),
                      'thrust_point_xyz_m': xyz(motor, 'thrust_point'), 'thrust_axis': xyz(motor, 'thrust_axis'),
                      'propeller_catalog_id': prop['catalog_id'], 'disc_center_xyz_m': xyz(prop, 'station'),
                      'disc_diameter_m': 0.254, 'interference': 'uncut installation needs CAD review',
                      'required_cutout': 'Review motor recess and swept-disc cutout in CAD; workbook anticipates disc interference',
                      'W9': 'open', 'final_disc_clearance_m': .015},
    'primary': context('warm', 'expected', warm_air),
    'variations': [context(day, level, air) for day, air in [('warm', warm_air), ('cold', cold_air)]
                   for level in ('expected','low','high') if (day, level) != ('warm','expected')],
    'grid': grid, 'forward': 'pack_forward', 'aft': 'pack_aft',
    'cruise_placements': ['pack_forward','pack_aft'],
    'signed_control_stops_deg': {'left': [-20, 20], 'right': [-20, 20]}, 'static': True, 'launch': [{'id': 'initial', **point(8,'initial climb')},
                               {'id':'established', **point(10,'established climb')}],
    'climb_path_limit_deg': 15, 'climb_target_m_s': 1.5,
    'cruise': point(12,'declared cruise'), 'fast': point(16,'declared fast'),
    'low_speed': point(8,'bare neutral low-speed diagnostic')
}
Path(sys.argv[3]).write_text(json.dumps(fixture, indent=2) + '\n')

