// Solve one flow5 v7.58 aircraft with any number of surfaces and export what was actually solved.
//
// usage: tailed_worker REQUEST_DIR
//
// REQUEST_DIR/request.json  {"plane": xml, "polar": xml, "foils": [dat, ...], "alpha_deg": [...], "wake_deg": [...],
//                            "threads": n, "core_radius_m": r}
// Writes panels.csv (every solved triangle), wake.csv and result.json, all in the aircraft's own axes.
//
// flow5's fixed-speed runs always lay the wake along the mesh x axis. To lay it at wake_deg to the aircraft's x axis,
// the finished mesh is turned nose up by that angle about the CoG and solved at alpha - wake_deg. Zero is flow5's own
// choice, wake_deg = alpha is a wake along the free stream.
#include <QCoreApplication>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include <api.h>
#include <flow5-io.h>
#include <foil.h>
#include <fuse.h>
#include <objects2d.h>
#include <objects2d_globals.h>
#include <objects3d.h>
#include <panelanalysis.h>
#include <planeopp.h>
#include <planepolar.h>
#include <planetask.h>
#include <planexfl.h>
#include <units.h>
#include <utils.h>
#include <vortex.h>
#include <wingxfl.h>

#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <memory>
#include <sstream>
#include <stdexcept>

namespace fs = std::filesystem;

void require(bool condition, const std::string &message)
{
    if (!condition)
        throw std::runtime_error(message);
}

QJsonArray triple(const Vector3d &v) { return {v.x, v.y, v.z}; }

// Turns vectors of the solved mesh back to the aircraft's axes, x aft, y starboard, z up.
struct Back {
    double wake;
    Vector3d cog;
    Vector3d vector(const Vector3d &v) const
    {
        Vector3d r = v;
        r.rotateY(Vector3d(0, 0, 0), -wake);
        return r;
    }
    Vector3d point(const Vector3d &p) const { return vector(p - cog) + cog; }
};

QJsonObject loads(const AeroForces &f, const Back &back)
{
    // Forces are over q, moments over q about the polar's CoG.
    return {{"far_field_m2", triple(back.vector(f.Fff()))}, {"pressure_m2", triple(back.vector(f.Fsum()))},
            {"moment_m3", triple(back.vector(f.Mi()))}};
}

std::ofstream table(const fs::path &path)
{
    std::ofstream file(path);
    file.precision(12);
    return file;
}

void solve(const fs::path &dir, QJsonObject &result)
{
    QFile input(QString::fromStdString((dir / "request.json").string()));
    require(input.open(QIODevice::ReadOnly), "no request.json");
    const auto request = QJsonDocument::fromJson(input.readAll()).object();

    for (const auto &entry : request["foils"].toArray()) {
        const auto path = dir / "foils" / entry.toString().toStdString();
        auto foil = std::make_unique<Foil>();
        int line = 0;
        require(foil::readFoilFile(path.string(), foil.get(), line), "invalid foil " + path.string());
        require(!Objects2d::foil(foil->name()), "duplicate foil name " + foil->name());
        Objects2d::insertThisFoil(foil.release());
    }
    std::string log;
    auto *plane = io::importPlaneFromXML((dir / request["plane"].toString().toStdString()).string(), log);
    require(plane, "plane refused: " + log);
    Objects3d::addPlane(plane);
    for (int iw = 0; iw < plane->nWings(); ++iw)
        for (int is = 0; is < plane->wing(iw)->nSections(); ++is)
            require(Objects2d::foil(plane->wing(iw)->leftFoilName(is)) && Objects2d::foil(plane->wing(iw)->rightFoilName(is)),
                    "a section references an unavailable foil");
    auto *polar = io::importAnalysisFromXML((dir / request["polar"].toString().toStdString()).string(), log);
    require(polar, "polar refused: " + log);
    require(polar->type() == xfl::T1POLAR && polar->isTriangleMethod() && !polar->isViscous(),
            "only inviscid fixed-speed triangle analyses are supported");
    require(polar->planeName() == plane->name(), "plane and polar names differ");
    Objects3d::addPlanePolar(polar);

    if (request.contains("core_radius_m"))
        Vortex::setCoreRadius(request["core_radius_m"].toDouble());
    plane->makePlane(true, false, true);
    plane->makeTriMesh(!polar->bThinSurfaces());
    result["triangles"] = plane->refTriMesh().nPanels();
    const auto base = plane->refTriMesh();

    const auto alphas = request["alpha_deg"].toArray(), wakes = request["wake_deg"].toArray();
    require(alphas.size() == wakes.size() && !alphas.isEmpty(), "alpha_deg and wake_deg differ in length");
    std::map<double, std::vector<int>> groups;
    for (int k = 0; k < alphas.size(); ++k)
        groups[wakes[k].toDouble()].push_back(k);

    Task3d::setCancelled(false);
    PanelAnalysis::setMaxThreadCount(request["threads"].toInt(1));
    PanelAnalysis::setDoublePrecision(true);
    std::vector<QJsonObject> points(alphas.size());
    std::vector<std::vector<double>> cp(alphas.size()), mu(alphas.size());
    auto wakeFile = table(dir / "wake.csv");
    wakeFile << "wake_deg,x,y,z\n";
    auto panels = table(dir / "panels.csv");
    std::vector<std::string> shape;
    for (const auto &[wake, members] : groups) {
        const Back back{wake, polar->CoG()};
        plane->refTriMesh() = base;
        plane->refTriMesh().rotatePanels(back.cog, Vector3d(0, 1, 0), wake);
        Vector3d last;
        plane->refTriMesh().getLastTrailingPoint(last);
        plane->refTriMesh().makeWakePanels(polar->NXWakePanel4(), polar->wakePanelFactor(), last.x + polar->wakeLength(),
                                           Vector3d(1, 0, 0), true);
        plane->restoreMesh();
        for (const auto &p : plane->refTriMesh().wakePanels())
            for (int k = 0; k < 3; ++k) {
                const auto v = back.point(p.vertexAt(k));
                wakeFile << wake << "," << v.x << "," << v.y << "," << v.z << "\n";
            }

        std::vector<double> angles;
        for (int k : members)
            angles.push_back(alphas[k].toDouble() - wake);
        PlaneTask task;
        task.setObjects(plane, polar);
        task.setOppList(angles);
        task.setComputeDerivatives(false);
        task.setKeepOpps(true);
        task.outputToStdIO(true);
        task.run();
        require(!task.hasErrors(), "flow5 reported errors, see its log");
        const auto &opps = task.planeOppList();
        require(opps.size() == angles.size(), "flow5 dropped operating points");
        for (std::size_t j = 0; j < members.size(); ++j) {
            const auto *opp = opps[j];
            const auto &f = opp->aeroForces();
            require(std::abs(opp->alpha() - angles[j]) < 1e-9, "flow5 reordered the operating points");
            QJsonArray surfaces;
            for (int iw = 0; iw < opp->nWOpps(); ++iw)
                surfaces.append(loads(opp->WOpp(iw).aeroForces(), back));
            auto point = loads(f, back);
            point.insert("alpha_deg", opp->alpha() + wake);
            point.insert("wake_deg", wake);
            point.insert("speed_m_s", opp->QInf());
            point.insert("CL", f.CL());
            point.insert("CDi", f.CDi());
            point.insert("CY", f.CSide());
            point.insert("Cl", f.Cli());
            point.insert("Cm", f.Cmi());
            point.insert("Cn", f.Cni());
            point.insert("cog_m", triple(opp->cog()));
            point.insert("reference", QJsonArray{f.refArea(), f.refChord(), f.refSpan()});
            point.insert("surfaces", surfaces);
            points[members[j]] = point;
            for (int i = 0; i < plane->triMesh().nPanels(); ++i) {
                cp[members[j]].push_back((opp->Cp(3 * i) + opp->Cp(3 * i + 1) + opp->Cp(3 * i + 2)) / 3);
                mu[members[j]].push_back((opp->gamma(3 * i) + opp->gamma(3 * i + 1) + opp->gamma(3 * i + 2)) / 3);
            }
        }
        if (!shape.empty())
            continue;
        // The mesh the task solved, not the one that was asked for. part = surface index, or -1 for a body.
        const auto &mesh = plane->triMesh();
        for (int i = 0; i < mesh.nPanels(); ++i) {
            const auto &p = mesh.panelAt(i);
            int part = -1;
            for (int iw = 0; iw < plane->nWings(); ++iw)
                if (i >= plane->wing(iw)->firstPanel3Index() && i < plane->wing(iw)->firstPanel3Index() + plane->wing(iw)->nPanel3())
                    part = iw;
            std::ostringstream row;
            row.precision(12);
            row << part << "," << (p.isTopPanel() ? "top" : p.isBotPanel() ? "bottom" : p.isMidPanel() ? "mid" : p.isSidePanel() ? "side" : "body")
                << "," << p.isTrailing();
            for (int k = 0; k < 3; ++k) {
                const auto v = back.point(p.vertexAt(k));
                row << "," << v.x << "," << v.y << "," << v.z;
            }
            const auto n = back.vector(p.normal());
            row << "," << n.x << "," << n.y << "," << n.z << "," << p.area();
            shape.push_back(row.str());
        }
    }

    QJsonArray names, list;
    for (int iw = 0; iw < plane->nWings(); ++iw)
        names.append(QString::fromStdString(plane->wing(iw)->name()));
    for (const auto &point : points)
        list.append(point);
    result["surfaces"] = names;
    result["points"] = list;
    panels << "part,side,trailing,x1,y1,z1,x2,y2,z2,x3,y3,z3,nx,ny,nz,area";
    for (std::size_t k = 0; k < points.size(); ++k)
        panels << ",cp" << k << ",mu" << k;
    panels << "\n";
    for (std::size_t i = 0; i < shape.size(); ++i) {
        panels << shape[i];
        for (std::size_t k = 0; k < points.size(); ++k)
            panels << "," << cp[k][i] << "," << mu[k][i];
        panels << "\n";
    }
    require(panels.good() && wakeFile.good(), "export failed");
}

int main(int argc, char **argv)
{
    const QCoreApplication application(argc, argv);
    if (argc != 2) {
        std::cerr << "usage: tailed_worker REQUEST_DIR\n";
        return 2;
    }
    const fs::path dir = fs::absolute(argv[1]);
    globals::updateUnits();
    QJsonObject result;
    const auto start = std::chrono::steady_clock::now();
    try {
        solve(dir, result);
        result["status"] = "solved";
    } catch (const std::exception &error) {
        result["status"] = "refused";
        result["reason"] = QString::fromUtf8(error.what());
    }
    result["seconds"] = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
    QFile output(QString::fromStdString((dir / "result.json").string()));
    if (!output.open(QIODevice::WriteOnly) || output.write(QJsonDocument(result).toJson()) < 0)
        return 2;
    globals::deleteObjects();
    return result["status"].toString() == "solved" ? 0 : 1;
}
