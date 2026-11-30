"""Read-only repository discovery. Never installs, imports, or executes uploaded code."""

import ast
import io
import os
import re
import zipfile
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit

import httpx
import jwt
import yaml
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import github_installation

router = APIRouter(prefix="/api/projects", tags=["Project import"])
LIMIT = 12_000_000
SKIP = {
    "node_modules",
    ".git",
    ".venv",
    "venv",
    "dist",
    "build",
    "__pycache__",
    ".next",
    ".terraform",
}
EXT = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".json",
    ".tf",
    ".bicep",
    ".yaml",
    ".yml",
    ".sql",
    ".toml",
    ".txt",
    ".go",
    ".java",
}


def unpack(raw):
    files = {}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries = z.infolist()
            if len(entries) > 10000 or sum(i.file_size for i in entries) > 60_000_000:
                raise ValueError("Archive exceeds expanded file limits")
            paths = [PurePosixPath(i.filename) for i in entries if not i.is_dir()]
            roots = {p.parts[0] for p in paths if p.parts}
            strip = len(roots) == 1 and all(len(p.parts) > 1 for p in paths)
            for item in entries:
                p = PurePosixPath(item.filename)
                if p.is_absolute() or ".." in p.parts or "\\" in item.filename:
                    raise ValueError("Archive contains an unsafe path")
                if item.is_dir() or any(x in SKIP for x in p.parts):
                    continue
                if strip:
                    p = PurePosixPath(*p.parts[1:])
                if (
                    p.name.startswith((".env", "terraform.tfstate"))
                    or p.suffix in {".pem", ".key", ".tfstate"}
                    or p.name.endswith(".tfstate.json")
                ):
                    continue
                if p.suffix not in EXT and p.name != "Dockerfile":
                    continue
                if item.file_size > 300_000:
                    continue
                try:
                    content = z.read(item).decode("utf-8")
                except UnicodeDecodeError:
                    continue
                if "\x00" not in content:
                    files[str(p)] = content
                if len(files) > 1500:
                    raise ValueError("Too many source files; limit is 1500")
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise ValueError("Upload a valid, unencrypted ZIP archive") from exc
    return files


def compose_ocr(files, owned, command):
    """Identify a Tesseract call from a Compose Python module's local adapter."""
    if (
        not isinstance(command, list)
        or len(command) < 3
        or command[:2] != ["python", "-m"]
    ):
        return None
    from .sam_discovery import called_helpers, handler_source

    path, main = handler_source(
        {p: files[p] for p in owned}, {"Handler": f"{command[2]}.main"}
    )
    if main is None:
        return None
    for helper_path, helper in called_helpers(files, path, main):
        for node in ast.walk(helper):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "pytesseract"
            ):
                return f"{helper_path}:{node.lineno}"
    return None


def discover(files, name):
    services, edges, findings = [], [], []

    def add(label, model, role, evidence, owned):
        services.append(
            {
                "label": label,
                "service": model,
                "role": role,
                "evidence": evidence,
                "files": owned,
            }
        )
        return len(services) - 1

    compose = [
        (p, t)
        for p, t in files.items()
        if PurePosixPath(p).name
        in {"compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml"}
    ]
    for path, text in compose:
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError:
            findings.append(f"{path}: could not parse Compose YAML")
            continue
        if not isinstance(doc, dict) or not isinstance(doc.get("services"), dict):
            continue
        ids = {}
        for label, spec in doc["services"].items():
            if not isinstance(spec, dict):
                continue
            image = str(spec.get("image", "")).split("/")[-1].split(":")[0]
            model = {
                "postgres": "Local:postgres",
                "mysql": "Local:mysql",
                "redis": "Local:redis",
            }.get(image)
            build = spec.get("build")
            command = spec.get("command", [])
            is_migration = isinstance(command, list) and command[:2] == [
                "alembic",
                "upgrade",
            ]
            if not model and not build:
                findings.append(
                    f"{label}: image {image or 'unreported'} needs manual classification; omitted from simulation"
                )
                continue
            model = model or ("Local:job" if is_migration else "Local:container")
            context = (
                build
                if isinstance(build, str)
                else build.get("context", ".")
                if isinstance(build, dict)
                else "."
            )
            base = PurePosixPath(path).parent / str(context)
            if ".." in base.parts or base.is_absolute():
                owned = []
                findings.append(
                    f"{label}: build context is outside the imported subtree; source attachment needs review"
                )
            else:
                prefix = str(base).rstrip("/")
                owned = [
                    p
                    for p in files
                    if (prefix == "." or p.startswith(prefix + "/"))
                    and PurePosixPath(p).suffix
                    in (
                        {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".java"}
                        if build
                        else {".sql"}
                    )
                ]
            role = (
                "One-time database migration"
                if is_migration
                else "Application runtime"
                if build and model == "Local:container"
                else "Local dependency"
            )
            ocr_source = compose_ocr(files, owned, command)
            if ocr_source:
                role += " · includes local Tesseract OCR"
                findings.append(
                    f"{label}: Tesseract call found at {ocr_source}. OCR runs inside this container."
                )
            if is_migration:
                findings.append(
                    f"{label}: migration is a deployment-time job. Its model card is only a simulation equivalent."
                )
            ids[label] = add(
                str(label), model, role, f"{path} → services.{label}", owned[:100]
            )
        for label, spec in doc["services"].items():
            if label not in ids or not isinstance(spec, dict):
                continue
            # Only explicit service host references imply a runtime call. depends_on alone does not.
            env = spec.get("environment", {})
            values = (
                list(env.values())
                if isinstance(env, dict)
                else env
                if isinstance(env, list)
                else []
            )
            for target, index in ids.items():
                if target != label and any(
                    re.search(r"(?<![\w-])" + re.escape(target) + r"(?=[:/]|$)", str(v))
                    for v in values
                ):
                    pair = [ids[label], index]
                    if pair not in edges:
                        edges.append(pair)
    if not services:
        manifests = [
            p
            for p in files
            if PurePosixPath(p).name
            in {
                "package.json",
                "pyproject.toml",
                "requirements.txt",
                "go.mod",
                "pom.xml",
                "Dockerfile",
            }
        ]
        for path in manifests:
            parent = PurePosixPath(path).parent
            if any(s["label"] == str(parent) for s in services):
                continue
            prefix = str(parent)
            owned = [
                p
                for p in files
                if (prefix == "." or p.startswith(prefix + "/"))
                and PurePosixPath(p).suffix
                in {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".java"}
            ]
            if owned:
                add(
                    prefix,
                    "Local:container",
                    "Inferred application; deployment not declared",
                    path,
                    owned[:100],
                )
        findings.append(
            "No supported Compose topology found. Runtime candidates come from project manifests; connections require review."
        )
    from .deployment_profiles import (
        azure_profiles,
        google_profiles,
        kubernetes_profiles,
        terraform_profiles,
    )
    from .repository_insights import inspect_sources
    from .sam_discovery import profiles

    deployment_profiles = [
        *profiles(files, name),
        *terraform_profiles(files, name),
        *azure_profiles(files, name),
        *google_profiles(files, name),
        *kubernetes_profiles(files, name),
    ][:24]
    from .library import configuration_profiles

    deployment_profiles.extend(configuration_profiles(files, name, deployment_profiles))
    if not services and not deployment_profiles:
        raise ValueError(
            "No supported application manifests or deployment resources found"
        )
    if len(services) > 60:
        raise ValueError("This import supports up to 60 services per architecture")

    local = {
        "id": "local",
        "label": "Local Compose" if compose else "Source layout",
        "source": ", ".join(path for path, _ in compose)
        if compose
        else "Project manifests",
        "name": name[:100],
        "services": services,
        "edges": edges,
        "findings": findings,
        "notice": "Graph inferred from local configuration. Source attachments may be shared between services with the same build context.",
    }
    variants = ([local] if services else []) + deployment_profiles
    initial = variants[0]
    used = {p for variant in variants for s in variant["services"] for p in s["files"]}
    return {
        "insights": inspect_sources(files),
        "manifest": {k: initial[k] for k in ("name", "services", "edges")},
        "profiles": variants,
        "files": {p: files[p] for p in used},
        "findings": initial["findings"],
        "scanned_files": len(files),
        "notice": initial["notice"],
    }


@router.post("/archive")
async def archive(request: Request):
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > LIMIT:
            raise HTTPException(413, "ZIP must be smaller than 12 MB")
    from .library import enrich

    try:
        return await enrich(discover(unpack(data), "Imported project"))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


class Github(BaseModel):
    url: str = Field(max_length=250)
    ref: str = Field(default="", max_length=150, pattern=r"^[A-Za-z0-9_./-]*$")


@router.post("/github")
async def github(body: Github):
    url = urlsplit(body.url)
    parts = url.path.strip("/").removesuffix(".git").split("/")
    if (
        url.scheme != "https"
        or url.netloc != "github.com"
        or len(parts) != 2
        or not all(
            re.fullmatch(r"[A-Za-z0-9_.-]+", p) and p not in {".", ".."} for p in parts
        )
        or url.query
        or url.fragment
    ):
        raise HTTPException(
            422,
            "Use https://github.com/owner/repository and enter the branch separately",
        )
    archive_ref = body.ref or "HEAD"
    address = (
        "https://codeload.github.com/"
        + "/".join(parts)
        + "/zip/"
        + quote(archive_ref, safe="")
    )
    data = bytearray()
    try:
        async with httpx.AsyncClient(
            timeout=30, trust_env=False, follow_redirects=False
        ) as client:
            token = os.getenv("FAULTLINE_GITHUB_TOKEN")
            repo = "/".join(parts)
            allowed = github_installation.allowlist()
            if repo.lower() in allowed and github_installation.configured():
                token = await github_installation.repository_token(client, repo)
            if token and repo.lower() in allowed:
                result = await client.get(
                    "https://api.github.com/repos/"
                    + "/".join(parts)
                    + "/zipball"
                    + ("/" + quote(body.ref, safe="") if body.ref else ""),
                    headers={
                        "Authorization": "Bearer " + token,
                        "Accept": "application/vnd.github+json",
                    },
                )
                if result.status_code != 302:
                    raise HTTPException(
                        422, "Authorized repository archive unavailable"
                    )
                address = result.headers.get("location", "")
                destination = urlsplit(address)
                if (
                    destination.scheme != "https"
                    or destination.netloc != "codeload.github.com"
                ):
                    raise HTTPException(
                        502, "GitHub returned an unsupported archive destination"
                    )
            # Never forward the repository credential to the redirected download host.
            async with client.stream("GET", address) as response:
                if response.status_code != 200:
                    raise HTTPException(
                        422,
                        "Public repository or branch not found. For private repositories, upload a ZIP export.",
                    )
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > LIMIT:
                        raise HTTPException(413, "Repository archive exceeds 12 MB")
        from .library import enrich

        return await enrich(discover(unpack(data), parts[1]))
    except (httpx.HTTPError, OSError, KeyError, jwt.PyJWTError):
        raise HTTPException(
            502, "GitHub import failed. Check installation access or upload a ZIP."
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/github/repositories")
def configured_repositories():
    return {
        "repositories": sorted(github_installation.allowlist())
        if (github_installation.configured() or os.getenv("FAULTLINE_GITHUB_TOKEN"))
        else []
    }
