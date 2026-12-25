"""Draw the triangles flow5 solved for wing, body and tail, coloured by pressure. Writes mesh.png.

usage: picture.py FOLDER       a finished run folder of mid_set4_tail_fin_0_no_fillet
"""
import sys
from pathlib import Path

import matplotlib
import numpy as np

import run as R

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402

corners, normal, _, states, _, cp = R.read(sys.argv[1])
k = int(np.abs(states[:, 1]).argmin())
scale = plt.Normalize(-.8, .6)
fig = plt.figure(figsize=(11, 6.4), facecolor="white")
ax = fig.add_axes([-.12, -.16, 1.24, 1.3], projection="3d")
ax.add_collection3d(Poly3DCollection(corners, facecolors=plt.cm.coolwarm_r(scale(cp[k])), edgecolors="#333", linewidths=.12))
limits = (0, .51), (-.385, .385), (-.1, .1)
ax.set(xlim=limits[0], ylim=limits[1], zlim=limits[2])
ax.set_box_aspect([b - a for a, b in limits], zoom=1.35)
ax.view_init(28, -128)
ax.set_axis_off()
fig.colorbar(plt.cm.ScalarMappable(scale, "coolwarm_r"), cax=fig.add_axes([.36, .1, .28, .025]), orientation="horizontal",
             label="Pressure coefficient. Body level, wing and tail at 4 degrees")
fig.savefig(Path(__file__).with_name("mesh.png"), dpi=110)
