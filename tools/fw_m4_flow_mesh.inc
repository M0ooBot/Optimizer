    // A matched singleton requests geometry from the same plane/task as its strip export.
    // Type 1 triangle analysis restores this base mesh at the start of each angle.
    if (angles.size() == 1 && !task.hasErrors() && task.planeOppList().size() == 1) {
        registeredPlane->restoreMesh();
        std::ofstream file(dir / "mesh.csv");
        file.precision(16);
        auto &mesh = registeredPlane->refTriMesh();
        for (int i = 0; i < mesh.nPanels(); ++i) {
            const auto &panel = mesh.panel(i);
            if (panel.isTrailing() && panel.isBotPanel()) {
                const auto vector = panel.trailingVortex();
                const auto midpoint = panel.midTrailingPoint();
                file << midpoint.x << "," << midpoint.y << "," << midpoint.z << ","
                     << vector.x << "," << vector.y << "," << vector.z << "\n";
            }
        }
        file.close();
        if (!file.good()) {
            summary["mesh_export_error"] = "mesh export failed";
        }
    }
