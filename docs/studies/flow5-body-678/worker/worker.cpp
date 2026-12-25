// Solve a given closed triangle mesh with flow5 v7.58's uniform-doublet panels, and a given wake.
//
// usage: body_worker FOLDER
//
// flow5's own task builds the mesh and the wake itself and cannot join a wing to a body. This program hands flow5's
// solver class a finished mesh. The influence coefficients, the internal zero-potential condition, the linear solve,
// the surface velocities and the pressures are flow5's code, called in the order of PlaneTask::T123458Loop.
//
// FOLDER/polar.xml   flow5 analysis file: reference sizes, moment point, speed
// FOLDER/mesh.bin    int32 nodes, triangles; double xyz[nodes][3]; int32 tri[triangles][6]:
//                    three nodes, side (0 plain, 1 upper trailing edge, 2 lower trailing edge), opposite triangle, part
//                    int32 neighbour[triangles][3]: across the edge opposite each vertex, -1 where the potential jumps
// FOLDER/wake.bin    int32 groups; per group: double wake_deg; int32 panels, alphas; double alpha[alphas];
//                    int32 column[panels]: the lower trailing-edge triangle that sets the strength; double xyz[panels][9]
// Writes solved.bin: int32 triangles, points; double per triangle: xyz[9], normal[3], area;
//                    double per point: wake_deg, alpha_deg; double per point and triangle: potential, Cp
#include <api.h>
#include <flow5-io.h>
#include <objects2d_globals.h>
#include <objects3d.h>
#include <objects_global.h>
#include <p3unianalysis.h>
#include <planepolar.h>
#include <trimesh.h>
#include <units.h>
#include <utils.h>
#include <vortex.h>

#include <QCoreApplication>

#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <vector>

namespace fs = std::filesystem;

void require(bool condition, const std::string &message)
{
    if (!condition)
        throw std::runtime_error(message);
}

struct Reader {
    std::ifstream file;
    explicit Reader(const fs::path &path) : file(path, std::ios::binary) { require(file.good(), "cannot open " + path.string()); }
    template <class T> std::vector<T> many(std::size_t n)
    {
        std::vector<T> values(n);
        file.read(reinterpret_cast<char *>(values.data()), n * sizeof(T));
        require(file.good() || n == 0, "input ends early");
        return values;
    }
    template <class T> T one() { return many<T>(1)[0]; }
};

struct Solver : P3UniAnalysis {
    std::vector<double> matrix, u, v, w, p, q, r;

    void prepare(bool keep)
    {
        makeUnitRHSVectors();
        makeInfluenceMatrix();
        require(!m_bMatrixError, "flow5 could not build the influence matrix");
        u = m_uRHS, v = m_vRHS, w = m_wRHS, p = m_pRHS, q = m_qRHS, r = m_rRHS;
        if (keep)
            matrix = m_aijd;
    }
    void factor(const std::vector<Panel3> &wake, const std::vector<int> &first, bool rebuild)
    {
        m_WakePanel3 = wake;
        for (std::size_t i = 0; i < first.size(); ++i)
            m_Panel3[i].setiWake(first[i]);
        if (rebuild) {
            if (matrix.empty())
                makeInfluenceMatrix();
            else
                m_aijd = matrix;
        }
        addWakeContribution();
        require(LUfactorize(), "singular matrix");
        m_uRHS = u, m_vRHS = v, m_wRHS = w, m_pRHS = p, m_qRHS = q, m_rRHS = r;
        backSubUnitRHS(m_uRHS.data(), m_vRHS.data(), m_wRHS.data(), nullptr, nullptr, nullptr);
        makeLocalVelocities(m_uRHS, m_vRHS, m_wRHS, m_uVLocal, m_vVLocal, m_wVLocal, objects::windDirection(0, 0));
    }
    void point(double alpha, std::vector<double> &mu, std::vector<double> &cp)
    {
        makeUnitDoubletStrengths(alpha, 0);
        std::vector<Vector3d> local, wind(nPanels(), objects::windDirection(alpha, 0));
        combineLocalVelocities(alpha, 0, local);
        computeOnBodyCp(wind, local, m_Cp);
        for (int i = 0; i < nPanels(); ++i) {
            mu.push_back(m_Mu[3 * i]);
            cp.push_back((m_Cp[3 * i] + m_Cp[3 * i + 1] + m_Cp[3 * i + 2]) / 3);
        }
    }
};

void solve(const fs::path &dir)
{
    std::string log;
    std::unique_ptr<PlanePolar> polar(io::importAnalysisFromXML((dir / "polar.xml").string(), log));
    require(polar && polar->isTriUniformMethod() && polar->bDirichlet() && !polar->isViscous(), "polar refused: " + log);
    Vortex::setCoreRadius(1e-7);

    Reader in(dir / "mesh.bin");
    const int nodes = in.one<int>(), count = in.one<int>();
    const auto xyz = in.many<double>(3 * nodes);
    const auto tri = in.many<int>(6 * count), near = in.many<int>(3 * count);
    TriMesh mesh;
    for (int i = 0; i < count; ++i) {
        Node n[3];
        for (int k = 0; k < 3; ++k) {
            const int id = tri[6 * i + k];
            require(id >= 0 && id < nodes, "bad node");
            n[k] = Node(xyz[3 * id], xyz[3 * id + 1], xyz[3 * id + 2]);
            n[k].setIndex(id);
        }
        Panel3 panel(n[0], n[1], n[2]);
        require(!panel.isNullTriangle(), "flat triangle " + std::to_string(i));
        const int side = tri[6 * i + 3];
        panel.setSurfacePosition(side == 1 ? xfl::TOPSURFACE : side == 2 ? xfl::BOTSURFACE : xfl::FUSESURFACE);
        panel.setTrailing(side != 0);
        panel.setOppositeIndex(tri[6 * i + 4]);
        panel.setLeftWingPanel(false);
        panel.setIndex(i);
        for (int k = 0; k < 3; ++k)
            if (near[3 * i + k] >= 0)
                panel.setNeighbour(near[3 * i + k], k);
        mesh.addPanel(panel);
        mesh.lastPanel().setIndex(i);
    }

    PanelAnalysis::setMaxThreadCount(3);
    PanelAnalysis::setDoublePrecision(true);
    Solver solver;
    solver.setAnalysisStatus(xfl::RUNNING);
    solver.setTriMesh(mesh);
    require(solver.initializeAnalysis(polar.get(), 1), "no memory for the matrix");

    Reader wakes(dir / "wake.bin");
    const int groups = wakes.one<int>();
    solver.prepare(groups > 1 && count < 11000);
    std::vector<double> where, values;
    int points = 0;
    for (int g = 0; g < groups; ++g) {
        const double direction = wakes.one<double>();
        const int panels = wakes.one<int>(), angles = wakes.one<int>();
        const auto alphas = wakes.many<double>(angles);
        const auto column = wakes.many<int>(panels);
        const auto corner = wakes.many<double>(9 * panels);
        std::vector<Panel3> wake;
        std::vector<int> first(count, -1);
        for (int i = 0; i < panels; ++i) {  // a column's panels lie next to each other, flow5 walks through them
            Node n[3];
            for (int k = 0; k < 3; ++k)
                n[k] = Node(corner[9 * i + 3 * k], corner[9 * i + 3 * k + 1], corner[9 * i + 3 * k + 2]);
            Panel3 panel(n[0], n[1], n[2]);
            require(!panel.isNullTriangle(), "flat wake triangle");
            panel.setIndex(i);
            panel.setAsWakePanel();
            const bool start = i == 0 || column[i - 1] != column[i], end = i + 1 == panels || column[i + 1] != column[i];
            if (start) {
                require(tri[6 * column[i] + 3] == 2 && first[column[i]] < 0, "bad wake column");
                first[column[i]] = first[tri[6 * column[i] + 4]] = i;
            }
            panel.setUpstreamIndex(start ? -1 : i - 1);
            panel.setDownstreamIndex(end ? -1 : i + 1);
            wake.push_back(panel);
        }
        for (int i = 0; i < count; ++i)
            require((first[i] >= 0) == (tri[6 * i + 3] != 0), "a trailing edge has no wake");
        solver.factor(wake, first, g > 0);
        for (double alpha : alphas) {
            where.insert(where.end(), {direction, alpha});
            solver.point(alpha, values, values);
            ++points;
        }
    }
    std::ofstream out(dir / "solved.bin", std::ios::binary);
    const auto put = [&](const auto *data, std::size_t n) { out.write(reinterpret_cast<const char *>(data), n * sizeof(*data)); };
    const int sizes[2] = {solver.nPanels(), points};
    put(sizes, 2);
    for (int i = 0; i < solver.nPanels(); ++i) {
        const Panel3 &panel = solver.panel3At(i);
        std::vector<double> row;
        for (int k = 0; k < 3; ++k)
            row.insert(row.end(), {panel.vertexAt(k).x, panel.vertexAt(k).y, panel.vertexAt(k).z});
        row.insert(row.end(), {panel.normal().x, panel.normal().y, panel.normal().z, panel.area()});
        put(row.data(), row.size());
    }
    put(where.data(), where.size());
    put(values.data(), values.size());  // interleaved: potential, Cp of triangle 0, then triangle 1, ...
    require(out.good(), "cannot write solved.bin");
}

int main(int argc, char **argv)
{
    const QCoreApplication application(argc, argv);
    globals::updateUnits();
    try {
        require(argc == 2, "usage: body_worker FOLDER");
        solve(fs::absolute(argv[1]));
    } catch (const std::exception &error) {
        std::cerr << "refused: " << error.what() << "\n";
        return 1;
    }
    return 0;
}
