"""Synthetic evidence only. No filesystem, process or native acquisition calls."""

import copy
import hashlib
import posixpath
import stat
import struct
import unittest

from cache_evidence import (BUILD_SOURCE_SHA256, EvidenceError, GATES, MAGIC, build_wrapper_argv, decode_scoped_cache,
                            verify_compiler_selection, verify_evidence as evaluate)


def image(rows):
    base = 48 + 24 * len(rows)
    strings = bytearray()
    entries = bytearray()
    for name, target, flags, version, hwcap in rows:
        first = base + len(strings)
        strings.extend(name.encode("ascii") + b"\0")
        second = base + len(strings)
        strings.extend(target.encode("ascii") + b"\0")
        entries.extend(struct.pack("<IIIIQ", flags, first, second, version, hwcap))
    return MAGIC + struct.pack("<II", len(rows), len(strings)) + b"\0" * 20 + entries + strings


def file(path, ino, size, sha, canonical=None):
    links = []
    if canonical is not None and path != canonical:
        links.append({"path": path, "target": canonical, "mount_id": 5,
                      "stamp": [13, ino + 20, stat.S_IFLNK | 0o777, 0, 0, 1, len(canonical), 73, 79]})
    return {"path": path, "identity": {"canonical": canonical or path, "mount_id": 5,
                                      "stamp": [13, ino, stat.S_IFREG | 0o644, 0, 0, 1, size, 81, 83],
                                      "links": links},
            "sha256": sha}


def read(expected):
    identity = expected["identity"]
    handle = {name: copy.deepcopy(identity[name]) for name in ("canonical", "mount_id", "stamp")}
    handle["token"] = "synthetic retained handle"
    return {"path": expected["path"], "path_before": copy.deepcopy(identity), "path_after": copy.deepcopy(identity),
            "handle_before": copy.deepcopy(handle), "handle_after": copy.deepcopy(handle),
            "size": identity["stamp"][6], "sha256": expected["sha256"]}


def example():
    # All paths, device identities, clocks, library names and bytes are invented.
    alias, library, interpreter = "/sample/lib/alias.so", "/sample/lib/core.so", "/sample/lib/loader.so"
    soname = "libsample.so"
    rows = [(soname, alias, 3, 0, 0), (soname, library, 3, 0, 0)]
    raw = image(rows)
    mount = {"mount_id": 5, "parent_id": 4, "device": 13, "root": "/", "target": "/",
             "filesystem": "samplefs", "source": "synthetic"}
    targets = {alias: file(alias, 88, 51, "1" * 64, library),
               library: file(library, 88, 51, "1" * 64),
               interpreter: file(interpreter, 89, 27, "2" * 64)}
    untraversed = ["/sample/include/one", "/sample/include/two"]
    search = {
        "working_directory": "/sample/work",
        "environment": {"PATH": "/sample/bin", "LC_ALL": "C", "HOME": "/sample", "TMPDIR": "/sample/tmp"},
        "program_directories": ["/sample/bin"], "include_paths": ["/sample/include"], "library_directories": ["/sample/lib"],
        "programs": {role: {"path": f"/sample/bin/{role}", "sha256": "3" * 64}
                     for role in ("driver", "frontend", "link_helper", "assembler", "linker")},
        "startup_files": {"startup": {"path": "/sample/lib/start.o", "sha256": "4" * 64}},
        "headers": {"header": {"path": "/sample/include/test.h", "sha256": "5" * 64}},
        "interpreter": interpreter, "dependencies": {soname: library}, "binary_search_paths": [],
        "untraversed_aliases": untraversed,
        "negative_checks": [{"kind": role, "path": f"/sample/negative/{role}", "result": "absent"}
                            for role in ("preload", "program", "header", "library", "specs", "hwcaps")] +
                           [{"kind": "alias", "path": item, "result": "not_traversed"} for item in untraversed],
    }
    context = {"boot_id": "11111111-2222-4333-8444-555555555555",
               "namespaces": {"mnt": "mnt:[10]", "pid": "pid:[11]", "user": "user:[12]"},
               "mounts": [mount], "source_sha256": "6" * 64}
    cache = file("/sample/cache", 90, len(raw), hashlib.sha256(raw).hexdigest())
    approved = {**context, "cache": cache, "mappings": {soname: [
                {"path": target, "flags": flag, "version": ver, "hwcap": cap} for _, target, flag, ver, cap in rows]},
                "targets": targets, "search": search,
                "schedule": {"not_before_utc_ns": 1000, "gates": dict(zip(GATES, (1100, 1200, 1300, 1400)))}}
    events = [
        {**copy.deepcopy(context), "gate": name, "evidence_sha256": str(index + 1) * 64,
         "before": {"utc_ns": 1005 + index * 100, "monotonic_before_ns": 501 + index * 100,
                    "monotonic_after_ns": 503 + index * 100},
         "after": {"utc_ns": 1015 + index * 100, "monotonic_before_ns": 511 + index * 100,
                   "monotonic_after_ns": 513 + index * 100},
         "cache_read": read(cache), "targets": {path: read(value) for path, value in targets.items()},
         "search": copy.deepcopy(search)}
        for index, name in enumerate(GATES)
    ]
    return approved, events, [raw] * 4


def reference_inputs(approved):
    """Make independent synthetic reference inputs for the positive fixture."""
    def role(expected, elf=None):
        identity = expected["identity"]
        return {"canonical": identity["canonical"], "elf": elf,
                "file": {"stamp": identity["stamp"], "sha256": expected["sha256"]},
                "links": [{k: v for k, v in node.items() if k != "mount_id"} for node in identity["links"]]}

    search = approved["search"]
    roles = {expected["path"]: role(expected) for expected in [approved["cache"], *approved["targets"].values()]}
    program_roles = {name: entry["path"] for name, entry in search["programs"].items()}
    startup_roles = {name: entry["path"] for name, entry in search["startup_files"].items()}
    for i, (name, entry) in enumerate((*search["programs"].items(), *search["startup_files"].items()), 300):
        elf = ({"interpreter": [search["interpreter"]], "needed": list(search["dependencies"])} if name == "driver"
               else None)
        roles[entry["path"]] = role(file(entry["path"], i, 200, entry["sha256"]), elf)
    header_records, header_sets = {}, {}
    for i, (name, entry) in enumerate(search["headers"].items(), 400):
        tree, leaf = posixpath.split(entry["path"])
        header_records[name] = [tree, leaf]
        header_sets.setdefault(tree, {})[leaf] = role(file(entry["path"], i, 60, entry["sha256"]))
    aliases = {path: {"canonical": path, "links": [], "stamp": [13, i, stat.S_IFDIR | 0o755, 0, 0, 1, 40, 81, 83]}
               for i, path in enumerate(search["untraversed_aliases"], 500)}
    reference = {"roles": roles, "header_sets": header_sets, "include_directory_aliases_not_traversed": aliases}
    commitment = {"search": search, "mappings": approved["mappings"], "program_roles": program_roles,
                  "startup_roles": startup_roles, "header_records": header_records,
                  "target_roles": {path: {"role": path, "links": row["identity"]["links"]}
                                   for path, row in approved["targets"].items()}}
    return copy.deepcopy(reference), copy.deepcopy(commitment)


def verify_evidence(approved, events, raw, *, reference=None, search_reference=None, **options):
    baseline, commitment = reference_inputs(example()[0])
    return evaluate(approved, events, raw, reference=reference if reference is not None else baseline,
                    search_reference=search_reference if search_reference is not None else commitment, **options)


def compiler_fixture():
    search = example()[0]["search"]
    driver, cwd, env = search["programs"]["driver"], search["working_directory"], search["environment"]
    command = {"cwd": cwd, "environment": env, "source_sha256": driver["sha256"],
               "argv": build_wrapper_argv(driver["path"], cwd, env, "run.scope")}
    bindings = {"scope_path": "/synthetic/cgroups/run.scope", "artifact_path": cwd + "/leader_sibling",
                "build_source": {"path": cwd + "/leader_sibling.c", "sha256": BUILD_SOURCE_SHA256}}
    return command, search, bindings


def header_fixture(path, canonical, links):
    approved, events, raw = example()
    approved["search"]["headers"]["header"]["path"] = path
    for event in events:
        event["search"] = copy.deepcopy(approved["search"])
    reference, commitment = reference_inputs(approved)
    tree, leaf = commitment["header_records"]["header"]
    reference["header_sets"][tree][leaf].update(canonical=canonical, links=links)
    return approved, events, raw, reference, commitment


def link(path, target, inode):
    return {"path": path, "target": target, "stamp": [13, inode, stat.S_IFLNK | 0o777, 0, 0, 1, len(target), 71, 73]}


class CacheEvidenceTests(unittest.TestCase):
    def test_unchanged_and_initial_only(self):
        a, events, raw = example()
        whole = verify_evidence(a, events, raw)
        first = verify_evidence(a, events[:1], raw[:1], first_only=True)
        self.assertEqual(first["phase"], "first")
        self.assertEqual(whole["phase"], "through_close")
        self.assertEqual(whole["gates"], list(GATES))
        self.assertEqual(whole["cache_sha256"], a["cache"]["sha256"])
        self.assertEqual(whole["cache_stamp"], a["cache"]["identity"]["stamp"])
        for key in ("scope_sha256", "cache_sha256", "mapping_sha256", "search_sha256"):
            self.assertEqual(whole[key], first[key])

    def test_explicit_pre_dispatch_prefix_is_not_first_or_closure(self):
        a, events, raw = example()
        pre = verify_evidence(a, events[:2], raw[:2], pre_dispatch_only=True)
        self.assertEqual((pre["phase"], pre["gates"]), ("pre_dispatch", list(GATES[:2])))
        for seq, images, options in ((events[:1], raw[:1], {"pre_dispatch_only": True}),
                                     (events[:2], raw[:2], {}),
                                     (events[:1], raw[:1], {"first_only": True, "pre_dispatch_only": True})):
            with self.assertRaises(EvidenceError):
                verify_evidence(a, seq, images, **options)

    def test_new_boot_requires_its_own_exact_sample_expectations(self):
        a, events, raw = example()
        prior = copy.deepcopy(a)
        a["boot_id"] = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
        a["cache"]["identity"]["stamp"][1] += 1
        a["cache"]["identity"]["stamp"][7] += 1
        a["cache"]["identity"]["stamp"][8] += 1
        for item in events:
            item["boot_id"] = a["boot_id"]
            item["cache_read"] = read(a["cache"])
        self.assertEqual(verify_evidence(a, events, raw)["boot_id"], a["boot_id"])
        with self.assertRaises(EvidenceError):
            verify_evidence(prior, events, raw)

    def test_changed_cache_bytes_or_decoded_rules_fail(self):
        a, events, raw = example()
        edited = bytearray(raw[2])
        edited[-2] = ord("x")
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw[:2] + [bytes(edited), raw[3]])
        a["mappings"]["libsample.so"][0]["version"] = 1
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)

    def test_unapproved_mapping_duplicate_or_string_bounds_fail(self):
        duplicate = ("libsample.so", "/sample/a.so", 3, 0, 0)
        with self.assertRaises(EvidenceError):
            decode_scoped_cache(image([duplicate, duplicate]), {"libsample.so"})
        raw = bytearray(image([duplicate]))
        struct.pack_into("<I", raw, 56, 4)
        with self.assertRaises(EvidenceError):
            decode_scoped_cache(bytes(raw), {"libsample.so"})

    def test_equal_bytes_do_not_excuse_same_boot_replacement(self):
        a, events, raw = example()
        replacement = copy.deepcopy(a["cache"])
        replacement["identity"]["stamp"][1] += 1
        events[2]["cache_read"] = read(replacement)
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)

    def test_every_before_after_stamp_and_original_handle_matters(self):
        for name in ("path_before", "path_after", "handle_before", "handle_after"):
            with self.subTest(name=name):
                a, events, raw = example()
                events[0]["cache_read"][name]["stamp"][8] += 1
                with self.assertRaises(EvidenceError):
                    verify_evidence(a, events, raw)
        a, events, raw = example()
        events[2]["cache_read"]["handle_after"]["token"] = "different descriptor lifetime"
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)

    def test_target_content_alias_and_identity_fail(self):
        for field in ("sha256", "alias", "mount"):
            with self.subTest(field=field):
                a, events, raw = example()
                sample = events[2]["targets"]["/sample/lib/alias.so"]
                if field == "sha256":
                    sample["sha256"] = "b" * 64
                elif field == "alias":
                    sample["path_after"]["links"][0]["target"] = "/sample/lib/replacement.so"
                else:
                    sample["handle_before"]["mount_id"] += 1
                with self.assertRaises(EvidenceError):
                    verify_evidence(a, events, raw)

    def test_chain_and_canonical_targets_cannot_conflict(self):
        alias_path = "/sample/lib/alias.so"
        for field in ("chain", "stamp", "digest"):
            with self.subTest(field=field):
                a, events, raw = example()
                target = a["targets"][alias_path]
                if field == "chain":
                    target["identity"]["links"][0]["target"] = "unknown.so"
                elif field == "stamp":
                    target["identity"]["stamp"][1] += 1
                else:
                    target["sha256"] = "b" * 64
                for event in events:
                    event["targets"][alias_path] = read(target)
                with self.assertRaises(EvidenceError):
                    verify_evidence(a, events, raw)
    def test_shared_parent_link_has_one_approved_identity(self):
        a, events, raw = example()
        alias_path, direct_path = "/sample/lib/alias.so", "/sample/lib/core.so"
        alias, direct = (a["targets"][key]["identity"] for key in (alias_path, direct_path))
        prefix = {"path": "/sample/lib", "target": "/sample/system", "mount_id": 5,
                  "stamp": [13, 200, stat.S_IFLNK | 0o777, 0, 0, 1, 14, 73, 79]}
        direct["links"] = [copy.deepcopy(prefix)]
        alias["links"][0].update(path="/sample/system/alias.so", target="core.so")
        alias["links"].insert(0, copy.deepcopy(prefix))
        direct["canonical"] = alias["canonical"] = "/sample/system/core.so"
        loader_path = "/sample/lib/loader.so"
        a["targets"][loader_path]["identity"].update(canonical="/sample/system/loader.so", links=[copy.deepcopy(prefix)])
        for event in events:
            for key in (alias_path, direct_path, loader_path):
                event["targets"][key] = read(a["targets"][key])
        ref, expected = reference_inputs(a)
        startup = {"canonical": "/sample/system/start.o",
                   "links": [{k: v for k, v in prefix.items() if k != "mount_id"}]}
        ref["roles"]["/sample/lib/start.o"].update(startup)
        self.assertEqual(verify_evidence(a, events, raw, reference=ref, search_reference=expected)["phase"], "through_close")
        alias["links"][0]["stamp"][7] += 1
        for event in events:
            event["targets"][alias_path] = read(a["targets"][alias_path])
        ref, expected = reference_inputs(a)
        ref["roles"]["/sample/lib/start.o"].update(startup)
        with self.assertRaisesRegex(EvidenceError, "conflicting object type or identity for a path"):
            verify_evidence(a, events, raw, reference=ref, search_reference=expected)

    def test_resealed_program_startup_and_header_do_not_replace_reference(self):
        for section, name in (("programs", "driver"), ("startup_files", "startup"), ("headers", "header")):
            with self.subTest(section=section):
                approved, events, raw = example()
                original, independent = reference_inputs(approved)
                approved["search"][section][name]["sha256"] = "0" * 64
                for event in events:
                    event["search"] = copy.deepcopy(approved["search"])
                with self.assertRaisesRegex(EvidenceError, "independent commitment"):
                    verify_evidence(approved, events, raw, reference=original, search_reference=independent)
                # Even a commitment with a consistent replacement cannot override the immutable file record.
                independent["search"] = copy.deepcopy(approved["search"])
                with self.assertRaisesRegex(EvidenceError, "immutable reference"):
                    verify_evidence(approved, events, raw, reference=original, search_reference=independent)

    def test_resealed_mapping_target_remains_bound_to_reference(self):
        a, events, raw = example()
        reference, commitment = reference_inputs(a)
        target = a["targets"]["/sample/lib/alias.so"]
        target["sha256"] = "0" * 64
        for event in events:
            event["targets"][target["path"]] = read(target)
        with self.assertRaisesRegex(EvidenceError, "loader mapping target differs"):
            verify_evidence(a, events, raw, reference=reference, search_reference=commitment)

    def test_globally_conflicting_cache_path_and_link_fails_despite_consistent_receipts(self):
        a, events, raw = example()
        target = a["targets"]["/sample/lib/alias.so"]
        first = target["identity"]["links"][0]
        first["target"] = a["cache"]["path"]
        target["identity"]["links"].append({
            "path": a["cache"]["path"], "target": target["identity"]["canonical"], "mount_id": 5,
            "stamp": [13, 216, stat.S_IFLNK | 0o777, 0, 0, 1, 20, 73, 79],
        })
        for event in events:
            event["targets"][target["path"]] = read(target)
        reference, commitment = reference_inputs(a)
        with self.assertRaisesRegex(EvidenceError, "conflicting object type or identity for a path"):
            verify_evidence(a, events, raw, reference=reference, search_reference=commitment)

    def test_same_physical_target_requires_equal_digests_and_allows_consistent_shared_file(self):
        a, events, raw = example()
        library = a["targets"]["/sample/lib/core.so"]
        alias = a["targets"]["/sample/lib/alias.so"]
        loader = a["targets"]["/sample/lib/loader.so"]
        library["identity"]["stamp"][5] = 2
        alias["identity"]["stamp"] = copy.deepcopy(library["identity"]["stamp"])
        loader["identity"]["stamp"] = copy.deepcopy(library["identity"]["stamp"])
        for event in events:
            event["targets"] = {path: read(value) for path, value in a["targets"].items()}
        reference, commitment = reference_inputs(a)
        with self.assertRaisesRegex(EvidenceError, "digest for a physical identity"):
            verify_evidence(a, events, raw, reference=reference, search_reference=commitment)
        loader["sha256"] = library["sha256"]
        for event in events:
            event["targets"][loader["path"]] = read(loader)
        reference, commitment = reference_inputs(a)
        self.assertEqual(verify_evidence(a, events, raw, reference=reference, search_reference=commitment)["phase"],
                         "through_close")

    def test_resealed_canonical_names_on_one_mount_require_distinct_links(self):
        a, events, raw = example()
        library = a["targets"]["/sample/lib/core.so"]
        loader = a["targets"]["/sample/lib/loader.so"]
        loader["sha256"] = library["sha256"]
        loader["identity"]["stamp"] = copy.deepcopy(library["identity"]["stamp"])
        for event in events:
            event["targets"][loader["path"]] = read(loader)
        reference, commitment = reference_inputs(a)
        with self.assertRaisesRegex(EvidenceError, "canonical names on one mount exceed observed link count"):
            verify_evidence(a, events, raw, reference=reference, search_reference=commitment)

        # The same physical file exposed by different mounts does not add links.
        placed = "/sample/bind/loader.so"
        a["targets"].pop(loader["path"])
        loader["path"] = loader["identity"]["canonical"] = placed
        loader["identity"]["mount_id"] = 6
        a["targets"][placed] = loader
        a["mounts"].append({"mount_id": 6, "parent_id": 5, "target": "/sample/bind",
                            "root": "/sample/lib", "filesystem": "samplefs", "source": "synthetic", "device": 13})
        a["search"]["interpreter"] = placed
        for event in events:
            event["mounts"] = copy.deepcopy(a["mounts"])
            event["search"] = copy.deepcopy(a["search"])
            event["targets"] = {path: read(value) for path, value in a["targets"].items()}
        reference, commitment = reference_inputs(a)
        self.assertEqual(verify_evidence(a, events, raw, reference=reference, search_reference=commitment)["phase"],
                         "through_close")

    def test_resealed_absence_conflicts_with_active_lookup_evidence(self):
        for name, path in (("program", "/sample/bin/driver"), ("header", "/sample/include/test.h"),
                           ("library", "/sample/lib/start.o"), ("library", "/sample/lib/loader.so"),
                           ("library", "/sample/lib/alias.so"), ("library", "/sample/lib/core.so"),
                           ("preload", "/sample/cache"), ("program", "/sample/bin"),
                           ("library", "/sample/include/one")):
            with self.subTest(path=path):
                a, events, raw = example()
                reference, commitment = reference_inputs(a)
                check = next(row for row in a["search"]["negative_checks"] if row["kind"] == name)
                check["path"] = path
                commitment["search"] = copy.deepcopy(a["search"])
                for event in events:
                    event["search"] = copy.deepcopy(a["search"])
                with self.assertRaisesRegex(EvidenceError, "absent lookup conflicts"):
                    verify_evidence(a, events, raw, reference=reference, search_reference=commitment)

    def test_optional_unsampled_lookup_directory_can_be_absent(self):
        a, events, raw = example()
        optional = "/sample/optional-include"
        a["search"]["include_paths"].append(optional)
        a["search"]["negative_checks"].append({"kind": "header", "path": optional, "result": "absent"})
        for event in events:
            event["search"] = copy.deepcopy(a["search"])
        reference, commitment = reference_inputs(a)
        self.assertEqual(verify_evidence(a, events, raw, reference=reference, search_reference=commitment)["phase"],
                         "through_close")

    def test_negative_lookup_cannot_hide_behind_known_parent_link(self):
        a, events, raw = example()
        reference, commitment = reference_inputs(a)
        row = copy.deepcopy(reference["roles"]["/sample/lib/core.so"])
        row["links"] = [{"path": "/sample/lookup", "target": "lib",
                         "stamp": [13, 600, stat.S_IFLNK | 0o777, 0, 0, 1, 3, 71, 73]}]
        reference["roles"]["/sample/lookup/core.so"] = row
        check = next(row for row in a["search"]["negative_checks"] if row["kind"] == "library")
        check["path"] = "/sample/lookup/loader.so"
        commitment["search"] = copy.deepcopy(a["search"])
        for event in events:
            event["search"] = copy.deepcopy(a["search"])
        with self.assertRaisesRegex(EvidenceError, "absent lookup conflicts"):
            verify_evidence(a, events, raw, reference=reference, search_reference=commitment)

    def test_negative_lookup_cannot_enter_excluded_alias(self):
        a, events, raw = example()
        reference, commitment = reference_inputs(a)
        check = next(row for row in a["search"]["negative_checks"] if row["kind"] == "header")
        check["path"] = a["search"]["untraversed_aliases"][0] + "/excluded.h"
        commitment["search"] = copy.deepcopy(a["search"])
        for event in events:
            event["search"] = copy.deepcopy(a["search"])
        with self.assertRaisesRegex(EvidenceError, "untraversed alias"):
            verify_evidence(a, events, raw, reference=reference, search_reference=commitment)

    def test_resealed_negative_lookup_resolves_dotdot_after_each_known_link(self):
        lookup = "/sample/lookup"
        for leaf in ("test.h", "absent.h"):
            with self.subTest(leaf=leaf):
                a, events, raw, ref, commitment = header_fixture(
                    "/sample/deep/kept/test.h", "/sample/deep/kept/test.h", [])
                extra = copy.deepcopy(ref["roles"]["/sample/lib/core.so"])
                extra.update(canonical="/sample/deep/kept/other.so",
                             links=[link(lookup, "hop/../kept", 660),
                                    link("/sample/hop", "/sample/deep/nested", 661)])
                extra["file"]["stamp"][1] = 662
                ref["roles"][lookup + "/other.so"] = extra
                check = next(row for row in a["search"]["negative_checks"] if row["kind"] == "header")
                check["path"] = lookup + "/" + leaf
                commitment["search"] = copy.deepcopy(a["search"])
                for event in events:
                    event["search"] = copy.deepcopy(a["search"])
                if leaf == "test.h":
                    with self.assertRaisesRegex(EvidenceError, "absent lookup conflicts"):
                        verify_evidence(a, events, raw, reference=ref, search_reference=commitment)
                else:
                    self.assertEqual(verify_evidence(a, events, raw, reference=ref,
                                                     search_reference=commitment)["phase"], "through_close")

    def test_resealed_negative_lookup_cannot_normalize_away_excluded_alias(self):
        a, events, raw = example()
        ref, commitment = reference_inputs(a)
        lookup = "/sample/lookup"
        excluded = a["search"]["untraversed_aliases"][0]
        extra = copy.deepcopy(ref["roles"]["/sample/lib/core.so"])
        extra.update(canonical=posixpath.dirname(excluded) + "/kept/other.so",
                     links=[link(lookup, excluded + "/../kept", 663)])
        extra["file"]["stamp"][1] = 664
        ref["roles"][lookup + "/other.so"] = extra
        check = next(row for row in a["search"]["negative_checks"] if row["kind"] == "header")
        check["path"] = lookup + "/absent.h"
        commitment["search"] = copy.deepcopy(a["search"])
        for event in events:
            event["search"] = copy.deepcopy(a["search"])
        with self.assertRaisesRegex(EvidenceError, "untraversed alias"):
            verify_evidence(a, events, raw, reference=ref, search_reference=commitment)

    def test_wrapper_must_select_driver_in_the_reviewed_executable_slot(self):
        command, search, bindings = compiler_fixture()
        driver = search["programs"]["driver"]["path"]
        self.assertEqual(command["argv"], [
            "/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--unit", "run.scope",
            "-p", "MemoryAccounting=yes", "-p", "MemoryMax=7516192768", "-p", "MemorySwapMax=0",
            "-p", "CPUQuota=100%", "-p", "TasksMax=8", "-p", "Delegate=no", "/usr/bin/taskset", "-c", "0-7",
            "/usr/bin/timeout", "--signal=TERM", "--kill-after=2s", "13s", "/usr/bin/env", "-i",
            "PATH=/sample/bin", "LC_ALL=C", "HOME=/sample", "TMPDIR=/sample/tmp", "/sample/bin/driver",
            "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread", "/sample/work/leader_sibling.c",
            "-o", "/sample/work/leader_sibling",
        ])
        verify_compiler_selection(command, search, **bindings)

        argv = command["argv"]
        position = argv.index(driver)
        for alternate in (["/sample/unapproved-wrapper", driver],
                          [*argv[:position], "/sample/other-compiler", *argv[position:]],
                          [*argv[:1], "--help", *argv[1:]],
                          [*argv[:5], "unrelated.scope", *argv[6:]],
                          [*argv[:position], "LD_PRELOAD=/sample/shadow.so", *argv[position:]],
                          [*argv[:-1], "/sample/unapproved-output"],
                          [driver, "-O0", "-o", "/sample/unapproved-output"],
                          ["-O0" if item == "-O2" else item for item in argv]):
            with self.subTest(argv=alternate), self.assertRaisesRegex(EvidenceError, "wrapped build vector differs"):
                self.assertEqual(alternate.count(driver), 1)
                verify_compiler_selection({**command, "argv": alternate}, search, **bindings)

    def test_exact_wrapper_still_needs_the_observed_source_driver_and_output(self):
        command, search, bindings = compiler_fixture()
        for changed in ({"build_source": {**bindings["build_source"], "sha256": "0" * 64}},
                        {"build_source": {**bindings["build_source"], "path": "/sample/unreviewed.c"}},
                        {"artifact_path": "/sample/unreviewed-output"}):
            with self.subTest(changed=changed), self.assertRaisesRegex(EvidenceError, "build source or output differs"):
                verify_compiler_selection(command, search, **{**bindings, **changed})
        with self.assertRaisesRegex(EvidenceError, "compiler driver"):
            verify_compiler_selection({**command, "source_sha256": "0" * 64}, search, **bindings)

    def test_active_wrapper_executable_cannot_be_claimed_absent(self):
        command, search, bindings = compiler_fixture()
        search["negative_checks"].append({"kind": "program", "path": "/usr/bin/timeout", "result": "absent"})
        with self.assertRaisesRegex(EvidenceError, "absent lookup conflicts"):
            verify_compiler_selection(command, search, **bindings)

    def test_resealed_selected_header_cannot_traverse_excluded_alias(self):
        excluded, outside = "/sample/include/one", "/sample/excluded-headers"
        first = link(excluded, outside, 620)
        redirect = link("/sample/include/redirect", "one", 621)
        for requested, links in ((excluded + "/test.h", [first]), (redirect["path"] + "/test.h", [redirect, first])):
            with self.subTest(requested=requested), self.assertRaisesRegex(EvidenceError, "untraversed alias"):
                a, events, raw, ref, commitment = header_fixture(requested, outside + "/test.h", links)
                ref["include_directory_aliases_not_traversed"][excluded].update(canonical=outside, links=[first])
                verify_evidence(a, events, raw, reference=ref, search_reference=commitment)

    def test_reference_canonical_ancestors_cannot_be_regular_or_symbolic(self):
        for parent in ("/sample/lib/core.so", "/sample/lib/alias.so"):
            with self.subTest(parent=parent), self.assertRaisesRegex(EvidenceError, "canonical path.*ancestor"):
                a, events, raw = example()
                ref, commitment = reference_inputs(a)
                row = copy.deepcopy(ref["roles"]["/sample/lib/core.so"])
                row["canonical"] = parent + "/impossible"
                row["file"]["stamp"][1] = 630
                # The independent search commitment, active profile and all observed gates stay fixed.
                ref["roles"]["/sample/unselected"] = row
                verify_evidence(a, events, raw, reference=ref, search_reference=commitment)

    def test_selected_known_parent_link_must_be_in_the_original_chain(self):
        alias = link("/sample/lookup", "include", 640)
        a, events, raw, ref, commitment = header_fixture("/sample/lookup/test.h", "/sample/include/test.h", [])
        extra = copy.deepcopy(ref["roles"]["/sample/lib/core.so"])
        extra.update(canonical="/sample/include/other.so", links=[alias])
        extra["file"]["stamp"][1] = 641
        ref["roles"]["/sample/lookup/other.so"] = extra
        with self.assertRaisesRegex(EvidenceError, "unrecorded or out-of-order link"):
            verify_evidence(a, events, raw, reference=ref, search_reference=commitment)
        ref["header_sets"]["/sample/lookup"]["test.h"]["links"] = [alias]
        self.assertEqual(verify_evidence(a, events, raw, reference=ref, search_reference=commitment)["phase"],
                         "through_close")

    def test_relative_target_resolves_dotdot_after_traversing_recorded_link(self):
        links = [link("/sample/lookup", "hop/../kept", 650), link("/sample/hop", "/sample/deep/nested", 651)]
        a, events, raw, ref, commitment = header_fixture("/sample/lookup/test.h", "/sample/deep/kept/test.h", links)
        self.assertEqual(verify_evidence(a, events, raw, reference=ref, search_reference=commitment)["phase"],
                         "through_close")
    def test_missing_repeated_and_reordered_checks_fail(self):
        a, events, raw = example()
        for track, images in ((events[:-1], raw[:-1]), (events[:2] + [events[1]] + events[3:], raw),
                              (events[:1] + list(reversed(events[1:])), raw), (events, raw[:-1])):
            with self.assertRaises(EvidenceError):
                verify_evidence(a, track, images)
        events[3]["evidence_sha256"] = events[0]["evidence_sha256"]
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)

    def test_same_bytes_do_not_excuse_mount_or_namespace_change(self):
        for key in ("boot", "namespace", "mount"):
            with self.subTest(key=key):
                a, events, raw = example()
                if key == "boot":
                    events[3]["boot_id"] = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
                elif key == "namespace":
                    events[3]["namespaces"]["mnt"] = "mnt:[110]"
                else:
                    events[3]["mounts"][0]["source"] = "different mount"
                with self.assertRaises(EvidenceError):
                    verify_evidence(a, events, raw)

    def test_lookup_guard_or_selected_input_change_fails(self):
        for key in ("header", "environment", "candidate"):
            with self.subTest(key=key):
                a, events, raw = example()
                if key == "header":
                    events[1]["search"]["headers"]["header"]["sha256"] = "a" * 64
                elif key == "environment":
                    events[1]["search"]["environment"]["LD_PRELOAD"] = "/sample/unknown.so"
                else:
                    events[1]["search"]["negative_checks"][0]["result"] = "observed"
                with self.assertRaises(EvidenceError):
                    verify_evidence(a, events, raw)

    def test_boolean_stamp_extra_role_or_missing_lookup_evidence_rejected(self):
        a, events, raw = example()
        events[1]["cache_read"]["handle_before"]["stamp"][5] = True
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)
        a, events, raw = example()
        events[2]["targets"]["/sample/unreviewed"] = events[2]["targets"]["/sample/lib/alias.so"]
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)
        a, events, raw = example()
        del a["search"]["programs"]["frontend"]
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)

    def test_expired_in_utc_or_monotonic_fails(self):
        a, events, raw = example()
        events[-1]["after"]["utc_ns"] = a["schedule"]["gates"]["closure"]
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)
        a, events, raw = example()
        events[-1]["after"]["monotonic_after_ns"] = 1002
        with self.assertRaises(EvidenceError):
            verify_evidence(a, events, raw)


if __name__ == "__main__":
    unittest.main()
