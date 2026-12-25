    if (std::getenv("FW_EXPORT_DOUBLETS")) {
        // One row per triangle: surface (1 top, 0 mid, -1 bottom, 2 tip), trailing flag, three vertices,
        // then for every operating point the three stored doublet densities.
        std::ofstream file(dir / "doublets.csv");
        file.precision(12);
        auto &mesh = registeredPlane->refTriMesh();
        for (int i = 0; i < mesh.nPanels(); ++i) {
            auto &p = mesh.panel(i);
            file << (p.isTopPanel() ? 1 : p.isMidPanel() ? 0 : p.isBotPanel() ? -1 : 2) << "," << p.isTrailing();
            for (int k = 0; k < 3; ++k)
                file << "," << p.vertexAt(k).x << "," << p.vertexAt(k).y << "," << p.vertexAt(k).z;
            for (const auto *opp : task.planeOppList())
                for (int k = 0; k < 3; ++k)
                    file << "," << opp->gamma(3 * i + k);
            file << "\n";
        }
        require(file.good(), "doublet export failed");
    }
