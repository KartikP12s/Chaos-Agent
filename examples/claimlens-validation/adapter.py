import os
from claimlens.main import create_app
from chaos.connected.hooks import FaultGate
from chaos.connected.sqlalchemy_adapter import install

app = create_app()
gate = FaultGate(
    os.environ["FAULTLINE_HOOK_TOKEN"],
    os.environ["CLAIMLENS_REVISION"],
    "api",
    [
        {
            "target": "db",
            "protocol": "sql",
            "resource": "claims",
            "operations": ["SELECT"],
        }
    ],
)
install(app, app.state.sessions.kw["bind"], gate)
