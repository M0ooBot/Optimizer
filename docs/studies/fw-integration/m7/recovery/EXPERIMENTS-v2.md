# Flying-wing public recovery configurations

The `fw-successor-routine-v1` engine offers four operator-enabled v2 configurations for public development. All four use the reviewed stock AVL executable. They are experimental and unqualified for verification, ranking or blind evaluation. Legacy remains the default, and `stock-direct-v1` remains the original direct control. [Operator guide](../../../../FW_ROUTINE_SERVICE.md), [public scope and decisions](STATUS.md)

| Configuration | Behavior |
| --- | --- |
| `stock-direct-v2` | Direct powered trim and exhaustive signed roll. Uses delivered thrust for powered equilibrium and records the requested setpoint separately. |
| `stock-powered-v2` | Bounded local powered prediction and direct verification, including bounded direct recovery when supported seed loads are unavailable. Exhaustive signed roll. |
| `stock-roll-v2` | Direct powered trim. Signed-roll forecasts prioritize direct checks by speed, sign and pitch setting. Each unproven setting receives a bounded direct check when its inputs permit it. |
| `stock-reduced-v2` | Combines powered and signed-roll recovery. Compare each switch independently on the same public inputs before judging the combined result. |

All four configurations use the v2 delivered-thrust method for direct powered trim, including powered rechecks. Each case keeps its existing work caps. The signed-roll 0.25° command band prioritizes checks. Forecasts remain provisional and are retracted when the evidence changes or the direct check settles. An empty physical travel interval is an analytical stop. A native probe can instead establish a balance failure or an unresolved check. Roll authority still requires support from the parent trim.

## Enable and request

Repeat `--routine-experiment ID` for each configuration being exercised. Use the static scheduler for these experiments.

```bash
"$SERVER_PYTHON" -m planeopt.mvp_server \
  --designs-root "$DESIGNS" --catalog "$CATALOG" --routine-avl "$STOCK_AVL" \
  --routine-experiment stock-direct-v2 --routine-experiment stock-roll-v2
```

Start with `screen_design` and pass the exact `configuration` explicitly, together with `engine: "fw-successor-routine-v1"`, the authenticated revision and `preview: true`. Review the configuration fingerprint, plan fingerprint, inputs and work bounds. A full request uses the same fields and sets `preview: false`.

A v2 configuration has a new method identity. Use a separate preview and saved run for every method switch, and retain the v1 run with its original schema and evidence. For `investigate`, use the same configuration as the parent. The service requires the parent’s bound inputs, package and method identity to match. Saved reads such as `get_evaluation` and `list_results` reopen a run by ID. [Saved reader guide](../../../../FW_SAVED_READER.md)

## Validate offline

The v2 schema covers requests, previews, results and progress envelopes. Its relative references resolve against the base v1 envelope schema. From the repository root, use Python with `jsonschema` installed to validate a JSON envelope with an explicit local registry. The registry uses the canonical schema URI without making a network request. [Recovery schema](experimental-v2.json), [base schema](../contract/schema-v1.json), [historical experimental schema](../contract/experimental-v1.json)

```bash
"$SERVER_PYTHON" - envelope.json <<'PY'
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

study = Path("docs/studies/fw-integration/m7")
base = json.loads((study / "contract/schema-v1.json").read_bytes())
schema = json.loads((study / "recovery/experimental-v2.json").read_bytes())
registry = Registry().with_resource(
    "https://schemas.planeopt.invalid/fw-routine/schema-v1.json",
    Resource.from_contents(base),
)
Draft202012Validator(schema, registry=registry).validate(
    json.loads(Path(sys.argv[1]).read_bytes())
)
PY
```
