#!/usr/bin/env python3
"""Wasmer Edge entry point for Sahana Eden 6.3.

The source repository is the Eden application. At startup this launcher obtains
the Web2py version pinned by Eden's official setup guide, mounts this checkout
as the /eden application, configures PostgreSQL from Wasmer's DB_* variables,
initializes the application database, and starts Rocket on the platform port.
"""
from __future__ import annotations

import os
import shutil
import ssl
import subprocess
import sys
import urllib.request
import certifi
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB2PY_VERSION_COMMIT = "9005306"
WEB2PY_ARCHIVE = (
    "https://github.com/web2py/web2py/archive/"
    f"{WEB2PY_VERSION_COMMIT}.zip"
)
WEB2PY_DIR = Path(os.environ.get("WEB2PY_DIR", "/tmp/web2py"))
APP_DIR = WEB2PY_DIR / "applications" / "eden"


def log(message: str) -> None:
    print(f"[Sahana Eden] {message}", flush=True)


def ensure_web2py() -> None:
    marker = WEB2PY_DIR / "web2py.py"
    if marker.is_file():
        return
    log("Fetching Web2py stable 3.3.3 source...")
    archive_path = Path("/tmp/web2py-stable.zip")
    request = urllib.request.Request(
        WEB2PY_ARCHIVE,
        headers={"User-Agent": "Sahana-Eden-Wasmer-Launcher"},
    )
    # Use certifi's Mozilla CA roots: the WASIX image may lack a system CA bundle.
    tls_context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, timeout=180, context=tls_context) as response:
        archive_path.write_bytes(response.read())
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall("/tmp/web2py-unpack")
        roots = [p for p in Path("/tmp/web2py-unpack").iterdir() if p.is_dir()]
        if not roots:
            raise RuntimeError("Web2py archive did not contain a source directory")
        if WEB2PY_DIR.exists():
            shutil.rmtree(WEB2PY_DIR)
        roots[0].rename(WEB2PY_DIR)
    archive_path.unlink(missing_ok=True)
    if not marker.is_file():
        raise RuntimeError("Web2py source download was incomplete")

    # GitHub source ZIP archives omit Git submodules. Web2py 3.3.3 pins
    # these exact submodule commits; fetch each one explicitly so the runtime
    # has the same dependency tree as a recursive Git checkout.
    submodules = {
        "pydal": ("web2py/pydal", "b515c362e83006e79f681ff6491e4a4ab8566acb"),
        "yatl": ("web2py/yatl", "c6983a51909f76c48f4a40c93eea7f485321cd3f"),
        "rocket3": ("web2py/rocket3", "4154030489ebab15b96d1f90a6f288cf4f64dd23"),
    }
    tls_context = ssl.create_default_context(cafile=certifi.where())
    for name, (repository, commit) in submodules.items():
        destination = WEB2PY_DIR / "gluon" / "packages" / name
        if destination.exists() and any(destination.iterdir()):
            continue
        log(f"Fetching Web2py dependency {name}...")
        url = f"https://github.com/{repository}/archive/{commit}.zip"
        request = urllib.request.Request(
            url, headers={"User-Agent": "Sahana-Eden-Wasmer-Launcher"}
        )
        with urllib.request.urlopen(request, timeout=180, context=tls_context) as response:
            payload = response.read()
        temp_zip = Path(f"/tmp/{name}-{commit}.zip")
        temp_dir = Path(f"/tmp/{name}-{commit}-unpack")
        temp_zip.write_bytes(payload)
        with zipfile.ZipFile(temp_zip) as archive:
            archive.extractall(temp_dir)
        roots = [p for p in temp_dir.iterdir() if p.is_dir()]
        if not roots:
            raise RuntimeError(f"Web2py dependency archive is empty: {name}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            shutil.rmtree(destination)
        roots[0].rename(destination)
        temp_zip.unlink(missing_ok=True)
        shutil.rmtree(temp_dir, ignore_errors=True)

    # Wasmer's WASIX runtime exposes the fcntl module, but the flock
    # syscall is not implemented. Do not rely on sys.platform here: the
    # runtime may report a different WASI/WASIX platform string.
    patch_portalocker_for_wasmer()


def patch_portalocker_for_wasmer() -> None:
    """Select Pydal's built-in no-lock fallback on this single-instance app."""
    portalocker = (
        WEB2PY_DIR / "gluon" / "packages" / "pydal" / "pydal"
        / "contrib" / "portalocker.py"
    )
    if not portalocker.is_file():
        raise RuntimeError(f"Pydal portalocker module not found: {portalocker}")
    source = portalocker.read_text(encoding="utf-8")
    posix_branch = 'elif os_locking == "posix":'
    patched_branch = 'elif os_locking == "posix" and False:'
    if patched_branch in source:
        log("Pydal no-lock fallback is already active.")
        return
    if posix_branch not in source:
        raise RuntimeError("Could not locate Pydal POSIX file-lock branch")
    source = source.replace(posix_branch, patched_branch, 1)
    portalocker.write_text(source, encoding="utf-8")
    log("Patched Pydal portalocker to use its no-lock fallback on Wasmer.")


def configure_eden() -> None:
    if not (ROOT / "modules" / "templates" / "000_config.py").is_file():
        raise RuntimeError("Eden source tree is incomplete: config template missing")
    APP_DIR.parent.mkdir(parents=True, exist_ok=True)
    if APP_DIR.exists() or APP_DIR.is_symlink():
        if APP_DIR.is_symlink() or APP_DIR.is_file():
            APP_DIR.unlink()
        else:
            shutil.rmtree(APP_DIR)
    try:
        APP_DIR.symlink_to(ROOT, target_is_directory=True)
    except OSError:
        shutil.copytree(
            ROOT,
            APP_DIR,
            ignore=shutil.ignore_patterns(".git", ".anybuild", "web2py", "__pycache__"),
        )

    config_path = APP_DIR / "models" / "000_config.py"
    template_path = APP_DIR / "modules" / "templates" / "000_config.py"
    if not config_path.exists():
        config_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(template_path, config_path)

    host = os.environ.get("DB_HOST")
    database = os.environ.get("DB_NAME")
    username = os.environ.get("DB_USERNAME")
    password = os.environ.get("DB_PASSWORD")
    port = os.environ.get("DB_PORT", "5432")
    if not all((host, database, username, password)):
        raise RuntimeError(
            "PostgreSQL is not configured. Enable Wasmer's managed PostgreSQL "
            "service and provide DB_HOST, DB_NAME, DB_USERNAME, DB_PASSWORD."
        )

    secret = os.environ.get("EDEN_HMAC_KEY")
    if not secret or len(secret) < 32:
        raise RuntimeError("Set EDEN_HMAC_KEY to a random secret of at least 32 characters.")

    # Start from Eden's unmodified upstream configuration template. Only
    # deployment-specific values are changed; all native Eden settings remain.
    template = template_path.read_text(encoding="utf-8")
    template = template.replace(
        "FINISHED_EDITING_CONFIG_FILE = False",
        "FINISHED_EDITING_CONFIG_FILE = True",
        1,
    )
    template = template.replace(
        'settings.base.template = "default"',
        'settings.base.template = "default"',
        1,
    )
    template = template.replace(
        'settings.auth.hmac_key = "akeytochange"',
        f"settings.auth.hmac_key = {secret!r}",
        1,
    )
    # Apply DB and production overrides after the official settings.import_template()
    # call, preserving the upstream template's complete configuration structure.
    marker = "settings.import_template()"
    if marker not in template:
        raise RuntimeError("Official Eden config template has no settings.import_template()")
    overrides = f'''\n\n# Wasmer Edge deployment overrides (secrets are injected at runtime)\nsettings.database.db_type = "postgres"\nsettings.database.host = {host!r}\nsettings.database.port = {int(port)}\nsettings.database.database = {database!r}\nsettings.database.username = {username!r}\nsettings.database.password = {password!r}\nsettings.base.system_name = "Sahana Eden"\nsettings.base.system_name_short = "Sahana Eden"\nsettings.base.public_url = {os.environ.get("PUBLIC_URL", "")!r}\nsettings.base.debug = False\nsettings.base.migrate = True\n'''
    template = template.replace(marker, marker + overrides, 1)
    config_path.write_text(template, encoding="utf-8")


def main() -> None:
    ensure_web2py()
    # Apply on every process start, including when Web2py already exists in /tmp.
    patch_portalocker_for_wasmer()
    configure_eden()

    port = int(os.environ.get("PORT", "8080"))
    admin_password = os.environ.get("WEB2PY_ADMIN_PASSWORD")
    if not admin_password:
        raise RuntimeError("Set WEB2PY_ADMIN_PASSWORD in Wasmer secrets.")

    noop = APP_DIR / "static" / "scripts" / "tools" / "noop.py"
    if not noop.is_file():
        raise RuntimeError("Eden database initialization script was not found.")

    # Fail before invoking PyDAL's migration path if its PostgreSQL driver
    # is absent. PyDAL 3.3.3's postgres adapter requires psycopg2.
    try:
        import psycopg2
    except Exception as error:
        raise RuntimeError(
            "PostgreSQL driver psycopg2 is unavailable in this Wasmer Python "
            "runtime. Confirm that the psycopg2-binary WASIX wheel was installed "
            "from requirements.txt; database migration was not started."
        ) from error
    log(f"PostgreSQL driver available: psycopg2 {psycopg2.__version__}")

    # Run Web2py's native shell API in this process. WASIX subprocess
    # execution can terminate with an opaque runtime exit code (45), hiding
    # the actual Eden model failure. The native API itself does not require
    # a child process and preserves Eden's normal model ordering/commit path.
    log("Running Eden initialization through Web2py native shell API in-process...")
    try:
        os.chdir(WEB2PY_DIR)
        web2py_path = str(WEB2PY_DIR)
        if web2py_path not in sys.path:
            sys.path.insert(0, web2py_path)
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from gluon.shell import run as web2py_shell_run

        log("Web2py shell API loaded")
        log("Importing official Eden models")
        script = os.path.join(
            "applications", "eden", "static", "scripts", "tools", "noop.py"
        )
        model_output = StringIO()
        with redirect_stdout(model_output), redirect_stderr(model_output):
            web2py_shell_run(
                "eden", plain=True, import_models=True, startfile=script
            )
        initialization_output = model_output.getvalue()
        for line in initialization_output.splitlines():
            log(f"[Eden model] {line}")
        if "Traceback (most recent call last):" in initialization_output:
            raise RuntimeError(
                "Web2py shell reported an Eden model/initialization exception."
            )
        log("Official Eden model initialization completed")
    except BaseException as error:
        log(f"Web2py native shell API raised: {error!r}")
        raise RuntimeError("Eden database initialization/migrations failed; see preceding Web2py traceback.") from error
    # Keep the process in the Web2py root. The previous launcher restored
    # the Eden checkout as cwd and then tried to execute the relative path
    # "web2py.py", which only exists inside WEB2PY_DIR. That made the final
    # server start fail even after database initialization had succeeded.
    #
    # Start Web2py through its own in-process entry point instead of execvpe:
    # this avoids relying on WASIX process replacement and preserves the
    # already-loaded runtime and its pinned dependencies.
    os.chdir(WEB2PY_DIR)
    if str(WEB2PY_DIR) not in sys.path:
        sys.path.insert(0, str(WEB2PY_DIR))
    sys.argv = [
        str(WEB2PY_DIR / "web2py.py"),
        "--no_gui",
        "-a", admin_password,
        "-i", "0.0.0.0",
        "-p", str(port),
    ]
    log(f"Starting Web2py Rocket in-process on 0.0.0.0:{port}")
    from gluon.widget import start as web2py_start
    web2py_start()


if __name__ == "__main__":
    main()
