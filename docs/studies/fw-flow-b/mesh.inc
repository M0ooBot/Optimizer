if (std::getenv("FW_EXPORT_VORTICES")) {
        std::ofstream file(dir / "mesh.csv");
        file.precision(16);
        auto &mesh = registeredPlane->refTriMesh();
        for (int i = 0; i < mesh.nPanels(); ++i) {
            auto &p = mesh.panel(i);
            if (p.isTrailing() && p.isBotPanel()) {
                const auto t = p.trailingVortex(), mid = p.midTrailingPoint();
                file << mid.x << "," << mid.y << "," << mid.z << ","
                     << t.x << "," << t.y << "," << t.z << "\n";
            }
        }
        require(file.good(), "mesh export failed");
    }
