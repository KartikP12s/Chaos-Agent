"""Create a random local workspace credential. Does not enable public hosting."""

import argparse, hashlib, json, os, secrets
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--name", required=True)
p.add_argument(
    "--role", choices=["viewer", "editor", "operator", "admin"], required=True
)
p.add_argument("--access-file", required=True)
p.add_argument("--credential-file", required=True)
a = p.parse_args()
path = Path(a.access_file)
users = json.loads(path.read_text()) if path.exists() else []
if any(u["name"] == a.name for u in users):
    raise SystemExit("User already exists; remove its old entry to revoke/replace it")
token = secrets.token_urlsafe(32)
fd = os.open(a.credential_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(token + "\n")
users.append(
    {
        "name": a.name,
        "role": a.role,
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
    }
)
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(users, f, indent=2)
print(
    "Credential written to "
    + a.credential_file
    + "; configure FAULTLINE_ACCESS_FILE="
    + str(path.resolve())
)
