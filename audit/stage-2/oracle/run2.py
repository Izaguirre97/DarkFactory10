import json, sys
sys.path.insert(0, "/root/df-ops/oficial10/run/seats/auditor/oracle")
import model2  # noqa
try:
    import planners2  # noqa
except ImportError:
    pass
loss, _ = model2.play(json.load(open(sys.argv[1])), sys.argv[2])
print(json.dumps({"value": loss}))
