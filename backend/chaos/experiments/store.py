import json, os, threading, uuid
from ..code_lab import ROOT

ROOT_DIR = ROOT / "artifacts" / "experiment-studio"
LOCK = threading.Lock()


def write(kind, value, id=None):
    id = id or uuid.uuid4().hex
    folder = ROOT_DIR / kind
    folder.mkdir(parents=True, exist_ok=True)
    value = {**value, "id": id}
    with LOCK:
        temp = folder / (id + ".tmp")
        temp.write_text(json.dumps(value, indent=2))
        os.replace(temp, folder / (id + ".json"))
    return value


def read(kind, id):
    if not id or not all(c in "0123456789abcdef" for c in id) or len(id) != 32:
        raise KeyError(id)
    path = ROOT_DIR / kind / (id + ".json")
    if not path.exists():
        raise KeyError(id)
    return json.loads(path.read_text())


def listing(kind):
    folder = ROOT_DIR / kind
    if not folder.exists():
        return []
    return [
        json.loads(p.read_text())
        for p in sorted(
            folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True
        )[:30]
    ]
