"""Immutable public anchors for the stock M7 CANDIDATE handoff."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[5]
M7 = "docs/studies/fw-integration/m7"
HANDOFF = "3f273682a0148bfa5d7cb1e445b33dde3f928593"
SOURCE = "de3bd999c077e7c7dbba3ab9d10bd3a967fa283a"
CONTRACT = "f8bf5a88701dc2564e90684ebcd1bf7e626f5edd"
WHEEL = "07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5"
MODEL = "1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce"
STOCK = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
FLOW5_WORKER = "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75"
FLOW5_LIBRARIES = {
    "libflow5-io-lib.so.1": "662e3509f0fd28200a15bf4c09b2316e2b045d63270c9cca72d4d8c23bca3b58",
    "libflow5-lib.so.1": "3d65efa4be4b4830cb6bd8df85d22e4d69a73ef2b7bf1e8d6bba64b5e0e8c5e0",
    "libXFoil.so.1": "42904e5b307dfffc5c5f7f3204bf3f5825a91f9995d47ce144eabb08fb5660dc",
}
CONFIGURATIONS = {"d": "stock-direct-v1", "r": "stock-reduced-v1"}
CONFIGURATION_SHA = {
    "d": "e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c",
    "r": "683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2",
}
MISSION_SHA = {
    "b19": "934a6d512ed82e1be57368040d8f56331a1fc88231dddab4d3d5b193b4caef68",
    "b06": "ec05201e9ce440b1cd2f4525fd6eabb0383b3660c717fb61240beb74dc41bf99",
}
PLAN_SHA = {
    ("b19", "d"): "4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea",
    ("b19", "r"): "f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925",
    ("b06", "d"): "31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4",
}
REQUEST_SHA = {
    ("b19", "nominal", "d"): "20cfdb2b44587ea941bbc96a1d801450c409de4253bb1470eca4c8de6dabe8b0",
    ("b19", "nominal", "r"): "a4e74e2aab413ebc7c9f84161fdb29fead3c50ce4e28f1f3a3e863670b85dfd6",
    ("b06", "nominal", "d"): "610f68fe3fad3a0229785b5e94c45c1f897b19cbc4ae1085dc0cd4a76da870d0",
    ("b06", "nominal", "r"): "faf8e27f50c4fc9fdcc70700b6db0e0a3a623b8087cb64a9daddc80a4d2fabbf",
    ("b19", "constrained", "d"): "4799cc7aa3b3fd45489f42c76a49851137a979f73a159af3d5fd34a2f4a484a2",
    ("b19", "constrained", "r"): "1b5ea15aeb0719602a3fd58f6187f1685e28370282b0937301641c91fd66e2db",
}
INPUT_MAP_SHA = {
    "b19": "5b676dd93065e17d889bf4ef0e3cacafe48bea8e5c81e61bc3ad9a22f6453d10",
    "b06": "58f22019ee1fc363986bc5507973c84185eb2f6a285277065b28247ef474d951",
}
STOCK_PREVIEWS_SHA = "159307ff0d25b3fff3587ab2845522d4a286467517c69591300b6f9d233095a6"
REDUCED_ARCHIVE_SHA = "5e8d53f760757e8fba08b0832a5abcd0fcca8e96fb1fad2f7f7dda2cc14370ee"
DIRECT_CLIENT = {
    "b19": ("cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837", "direct01-b19",
            "3a7c4ad2d733bd80b911d26c53eb48635900b196d0133b4b338063938471bd72"),
    "b06": ("5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c", "direct02-b06",
            "2d1cd9ee5cc0353749d5d8d5c61e61aeed03fc2383f4d27041f0153508d1fe7b"),
}
VSM_SHA = "4f5203a6d8474d185fffd950db5a25fcb2e95caf696318142b2b8e937e6b441a"
VSM_SOURCE = "a2a91cb02c05cef4c0201dfe2a666eba8e941f0f"


class CandidateMismatch(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise CandidateMismatch(message)


def canonical(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(raw):
    return sha256(raw).hexdigest()


def public_blob(git, path, expected):
    raw = subprocess.check_output([git, "show", f"{HANDOFF}:{M7}/{path}"], cwd=ROOT,
                                  stderr=subprocess.DEVNULL, timeout=30)
    require(digest(raw) == expected, "Public CANDIDATE artifact digest differs")
    return raw


def direct_inputs(git, workload):
    archive_sha, folder, result_sha = DIRECT_CLIENT[workload]
    data = public_blob(git, f"direct/{workload}-client.tar.gz", archive_sha)
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        result = archive.extractfile(f"{folder}/response.json").read()
    require(digest(result) == result_sha, "Archived DIRECT response digest differs")
    inputs = json.loads(result)["bindings"]["input_hashes"]
    require(digest(canonical(inputs)) == INPUT_MAP_SHA[workload], "Public DIRECT input hash map differs")
    return inputs


def stock_preview_archive(git):
    return public_blob(git, "candidate/stock-previews.tar.gz", STOCK_PREVIEWS_SHA)


def reduced_archive(git):
    return public_blob(git, "workflow/b19/reduced/b19-reduced-comparison.zip", REDUCED_ARCHIVE_SHA)


def reduced_bindings(git):
    with ZipFile(BytesIO(reduced_archive(git))) as archive:
        result = archive.read("reduced03-b19/response.json")
    require(digest(result) == "e745f64d60ed7dfe5ec5ccfccaf5b3f08328ea8d92f8bd76805c6b38fa482feb",
            "Published R response digest differs")
    return json.loads(result)["bindings"]["methods"]


def requests(git, workload, purpose):
    require((workload, purpose, "d") in REQUEST_SHA, "Unsupported workload and purpose")
    originals = {"d": public_blob(git, f"workflow/requests/{workload}-screen.json", REQUEST_SHA[workload, "nominal", "d"])}
    if workload == "b19":
        originals["r"] = public_blob(git, "workflow/requests/b19-reduced-screen.json", REQUEST_SHA[workload, "nominal", "r"])
    out = {}
    for side in CONFIGURATIONS:
        request = json.loads(originals.get(side, originals["d"]))
        request["arguments"]["configuration"] = CONFIGURATIONS[side]
        if purpose == "constrained":
            request["arguments"]["compute"]["cpu_limit"] = 2
        screen_raw = originals[side] if purpose == "nominal" and side in originals else canonical(request) + b"\n"
        require(digest(screen_raw) == REQUEST_SHA[workload, purpose, side], "Generated screen request digest differs")
        out[f"{side}-screen.json"] = screen_raw
        request["arguments"]["preview"] = True
        out[f"{side}-preview.json"] = canonical(request) + b"\n"
    return out
