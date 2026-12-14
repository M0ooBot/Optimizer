#include <QCoreApplication>
#include <QDomDocument>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>

#include <api.h>
#include <flow5-io.h>
#include <foil.h>
#include <objects2d.h>
#include <objects2d_globals.h>
#include <objects3d.h>
#include <panelanalysis.h>
#include <planepolar.h>
#include <planetask.h>
#include <planexfl.h>
#include <polar.h>
#include <polarnamemaker.h>
#include <units.h>
#include <utils.h>
#include <wingxfl.h>
#include <xfoiltask.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <vector>

namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

void require(bool condition, const std::string &message)
{
    if (!condition)
        throw std::runtime_error(message);
}

double elapsed(Clock::time_point start)
{
    return std::chrono::duration<double>(Clock::now() - start).count();
}

QDomElement readXml(const fs::path &path, const QString &root)
{
    QFile file(QString::fromStdString(path.string()));
    QDomDocument document;
    require(file.open(QIODevice::ReadOnly) && document.setContent(&file), "cannot read XML " + path.string());
    require(document.documentElement().tagName() == root, "incorrect root element in " + path.string());
    return document.documentElement();
}

fs::path member(const fs::path &directory, const QString &name)
{
    const fs::path relative = name.trimmed().toStdString();
    require(!relative.empty() && relative == relative.filename() && relative != "." && relative != "..",
            "expected an input filename inside the request");
    return directory / relative;
}

std::vector<double> numbers(const QDomElement &parent, const QString &tag, std::size_t maximum)
{
    const QStringList entries = parent.firstChildElement(tag).text().split(',');
    require(std::size_t(entries.size()) <= maximum, "too many values for " + tag.toStdString());
    std::vector<double> values;
    for (const auto &entry : entries) {
        bool ok = false;
        const double value = entry.toDouble(&ok);
        require(ok && std::isfinite(value), "invalid value for " + tag.toStdString());
        values.push_back(value);
    }
    return values;
}

std::vector<double> angleRange(const QDomElement &parent)
{
    const auto range = numbers(parent, "T12_Range", 3);
    require(range.size() == 3 && range[2] != 0 && std::abs(range[0]) <= 15 && std::abs(range[1]) <= 15,
            "unsupported Type 1 range");
    const double steps = (range[1] - range[0]) / range[2];
    require(steps >= 0 && steps <= 4 && std::abs(steps - std::round(steps)) < 1e-9,
            "Type 1 range must contain one to five evenly spaced points");
    std::vector<double> angles;
    for (int i = 0; i <= int(std::round(steps)); ++i)
        angles.push_back(range[0] + i * range[2]);
    return angles;
}

struct GlobalObjects {
    ~GlobalObjects()
    {
        globals::deleteObjects();
        globals::clearLog();
    }
};

void runRequest(const fs::path &dir, QJsonObject &summary)
{
    GlobalObjects cleanup;
    const auto script = readXml(dir / "probe.xml", "xflscript");
    const auto planeSettings = script.firstChildElement("Plane_analysis");
    const auto foilSettings = script.firstChildElement("foil_analysis");
    const auto polarFiles = planeSettings.firstChildElement("Plane_Analysis_Files").childNodes();
    const auto planeFiles = planeSettings.firstChildElement("Plane_Definition_Files").childNodes();
    require(polarFiles.size() == 1 && planeFiles.size() == 1, "one plane and one polar are required");
    require(planeSettings.firstChildElement("Foil_Polar_Files").isNull(),
            "external .plr import refused; generate the XFoil polars within the request");
    const auto angles = angleRange(planeSettings.firstChildElement("Plane_Analysis_Data"));
    const auto polarFile = member(dir, polarFiles.at(0).toElement().text());
    const auto planeFile = member(dir, planeFiles.at(0).toElement().text());
    const auto foilFiles = foilSettings.isNull()
        ? planeSettings.firstChildElement("Foil_Dat_Files")
        : foilSettings.firstChildElement("Foil_Files");

    auto start = Clock::now();
    std::vector<Foil *> foils;
    const auto options = foilSettings.firstChildElement("Options");
    for (auto entry = foilFiles.firstChildElement("Foil_File_Name"); !entry.isNull();
         entry = entry.nextSiblingElement("Foil_File_Name")) {
        require(foils.size() < 11, "foil budget exceeded");
        const auto path = member(dir / "foils", entry.text());
        auto foil = std::make_unique<Foil>();
        int errorLine = 0;
        require(foil::readFoilFile(path.string(), foil.get(), errorLine), "invalid foil " + path.string());
        require(!Objects2d::foil(foil->name()), "duplicate foil name " + foil->name());
        if (options.firstChildElement("Repanel_Foils").text() == "true")
            foil->initGeometry();
        foils.push_back(foil.get());
        Objects2d::insertThisFoil(foil.release());
    }

    std::string log;
    std::unique_ptr<PlaneXfl> plane(io::importPlaneFromXML(planeFile.string(), log));
    require(bool(plane), log);
    const auto polarXml = readXml(polarFile, "xflPlanePolar").firstChildElement("Polar");
    require(polarXml.firstChildElement("Plane_Name").text().toStdString() == plane->name()
            && !polarXml.firstChildElement("Polar_Name").text().isEmpty(), "plane/polar identity mismatch");
    for (int iw = 0; iw < plane->nWings(); ++iw) {
        const auto wing = plane->wing(iw);
        for (int section = 0; section < wing->nSections(); ++section) {
            require(Objects2d::foil(wing->leftFoilName(section)) && Objects2d::foil(wing->rightFoilName(section)),
                    "plane section references an unavailable foil");
        }
    }
    auto *registeredPlane = plane.release();
    Objects3d::addPlane(registeredPlane);
    std::unique_ptr<PlanePolar> polar(io::importAnalysisFromXML(polarFile.string(), log));
    require(bool(polar), log);
    require(polar->type() == xfl::T1POLAR && polar->isTriangleMethod(),
            "only Type 1 triangle analyses are supported");
    require(!polar->isViscous() || !foilSettings.isNull(), "required XFoil settings unavailable");
    auto *registeredPolar = polar.release();
    Objects3d::addPlanePolar(registeredPolar);
    summary["input_seconds"] = elapsed(start);
    summary["plane"] = QString::fromStdString(registeredPlane->name());
    summary["polar"] = QString::fromStdString(registeredPolar->name());
    summary["requested_3d_states"] = int(angles.size());

    start = Clock::now();
    if (!foilSettings.isNull()) {
        const auto batch = foilSettings.firstChildElement("Batch_Analysis_Data");
        const auto grid = batch.firstChildElement("Batch_Range");
        const auto reynolds = numbers(grid, "Reynolds", 5);
        const auto ncrit = numbers(grid, "NCrit", 5);
        const auto range = numbers(foilSettings.firstChildElement("OpPoint_Range"), "Alpha", 3);
        require(range == std::vector<double>{-8, 15, 0.5} && reynolds.size() == ncrit.size(),
                "foil range or Reynolds/Ncrit roster differs from the experiment");
        const double top = numbers(batch, "Forced_Top_Transition", 1).front();
        const double bottom = numbers(batch, "Forced_Bottom_Transition", 1).front();
        XFoilTask::setCancelled(false);
        // The v7.58 script parses Max_XFoil_Iterations but never applies it.
        XFoilTask::setMaxIterations(100);
        int foilJobs = 0;
        int foilInitFailures = 0;
        int foilPoints = 0;
        for (auto *foil : foils) {
            for (std::size_t i = 0; i < reynolds.size(); ++i) {
                auto *sectionPolar = Objects2d::createPolar(foil, xfl::T1POLAR, reynolds[i], 0, ncrit[i], top, bottom);
                sectionPolar->setMaType(1);
                sectionPolar->setReType(1);
                sectionPolar->setName(PolarNameMaker::makeName(sectionPolar));
                Objects2d::insertPolar(sectionPolar);
                Foil foilCopy;
                foilCopy.copy(foil);
                auto task = std::make_unique<XFoilTask>();
                task->setAlphaRange(range[0], range[1], range[2]);
                ++foilJobs;
                if (!task->initialize(foilCopy, sectionPolar, false)) {
                    ++foilInitFailures;
                    continue;
                }
                task->run();
                foilPoints += sectionPolar->dataSize();
            }
        }
        summary["xfoil_jobs"] = foilJobs;
        summary["xfoil_initialization_failures"] = foilInitFailures;
        summary["xfoil_returned_points"] = foilPoints;
        summary["xfoil_requested_states"] = foilJobs * 47;
        summary["xfoil_iteration_limit"] = 100;
    }
    summary["xfoil_seconds"] = elapsed(start);

    start = Clock::now();
    registeredPlane->makePlane(true, false, true);
    registeredPlane->makeTriMesh(!registeredPolar->bThinSurfaces());
    registeredPlane->refTriMesh().makeWakePanels(registeredPolar->NXWakePanel4(), registeredPolar->wakePanelFactor(),
                                                registeredPolar->wakeLength(), Vector3d(1, 0, 0), true);
    registeredPlane->restoreMesh();
    summary["triangles"] = registeredPlane->refTriMesh().nPanels();
    summary["mesh_constructions"] = 1;
    summary["mesh_seconds"] = elapsed(start);

    start = Clock::now();
    Task3d::setCancelled(false);
    PanelAnalysis::setMaxThreadCount(1);
    PanelAnalysis::setDoublePrecision(true);
    PlaneTask task;
    task.setObjects(registeredPlane, registeredPolar);
    task.setOppList(angles);
    task.setComputeDerivatives(false);
    task.setKeepOpps(true);
    task.outputToStdIO(true);
    task.run();
    summary["solve_seconds"] = elapsed(start);
    summary["plane_tasks"] = 1;
    summary["plane_task_errors"] = task.hasErrors();
    summary["retained_3d_points"] = int(task.planeOppList().size());

    start = Clock::now();
    const auto output = dir / "native";
    require(fs::create_directory(output), "request already contains a native output directory");
    const auto native = QString::fromStdString(output.string());
    require(io::exportAllWPolars(native, true) && io::exportAllPOpps(native, true, false),
            "aircraft export failed");
    if (!foilSettings.isNull())
        require(io::exportAllPolars(native + "/Foil_polars", xfl::CSV), "section polar export failed");
    summary["export_seconds"] = elapsed(start);
    summary["status"] = task.hasErrors() ? "numerical_errors" : "exported";
}

int main(int argc, char **argv)
{
    const QCoreApplication application(argc, argv);
    if (argc < 2 || argc > 6) {
        std::cerr << "usage: fw2_flow5_worker REQUEST_DIR [REQUEST_DIR ...]\n";
        return 2;
    }

    globals::updateUnits();
    xfl::setExportFileType(xfl::CSV);
    xfl::setCsvSeparator(",");
    for (int i = 1; i < argc; ++i) {
        const auto directory = fs::absolute(argv[i]);
        if (fs::exists(directory / "worker.json") || fs::exists(directory / "native")) {
            std::cerr << "request already has output " << directory << '\n';
            return 2;
        }
        const auto start = Clock::now();
        QJsonObject summary{{"request_index", i}};
        std::cout << "FW2_REQUEST " << i << std::endl;
        try {
            runRequest(directory, summary);
        } catch (const std::exception &error) {
            summary["status"] = "refused";
            summary["reason"] = QString::fromUtf8(error.what());
        }
        summary["wall_seconds"] = elapsed(start);
        QSaveFile output(QString::fromStdString((directory / "worker.json").string()));
        const auto data = QJsonDocument(summary).toJson();
        if (!output.open(QIODevice::WriteOnly) || output.write(data) != data.size() || !output.commit())
            return 2;
    }
    return 0;
}


