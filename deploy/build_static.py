#!/usr/bin/env python3
"""Export a stateless Dash app as a static site (GitHub Pages, any web host).

    pip install -r deploy/requirements-static.txt
    python deploy/build_static.py SRC OUT
    python -m http.server -d OUT        # then open http://localhost:8000

SRC is a flat folder holding app.py (with `app = Dash(...)` at module level)
and the files it reads. OUT is replaced.

How it works: the page, layout and Dash's JavaScript are rendered here, at
build time, so they load like any web page. Only callbacks need Python. A web
worker runs them in the visitor's browser with Pyodide, and the page's requests
to /_dash-update-component are passed to that worker instead of a server.

Limits: no secrets (visitors can read every file), pure-Python dependencies
only, and a fixed layout (not a function that changes per request). Dash is
pinned because newer releases need pydantic-core, which is compiled.
"""

import argparse
import base64
import compileall
import hashlib
import importlib
import io
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from importlib import metadata
from pathlib import Path
from py_compile import PycInvalidationMode

# Pyodide's core runtime, from npm. 0.29 is Python 3.13: build with 3.13 too.
PYODIDE_PYTHON = (3, 13)
PYODIDE_URL = "https://registry.npmjs.org/pyodide/-/pyodide-0.29.5.tgz"
PYODIDE_SHA512 = ("TkYrUv9m8QmfImADKRmpwZulL48E0uUaBSO+dvRQKyAJc0qh9gu7jn8btyHPh3NZm1r2IH2YrJh"
                  "Ir7Q2B9urAw==")
PYODIDE_FILES = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip",
                 "pyodide-lock.json"]

APP_SUFFIXES = {".py", ".json", ".css", ".csv", ".toml", ".txt"}
# Python packages are shipped without their browser assets, which are exported
# separately, and without compiled modules, which can't run in Pyodide.
SKIP_SUFFIXES = {".js", ".map", ".so", ".pyd", ".pyc", ".ts", ".html", ".exe", ".ipynb"}
SKIP_PACKAGES = {"setuptools", "pip"}

WORKER_JS = r"""
importScripts("./pyodide/pyodide.js");

const ready = (async () => {
  const [py, bundle] = await Promise.all([
    loadPyodide({ indexURL: new URL("./pyodide/", self.location.href).href }),
    fetch("./python.zip").then((r) => {
      if (!r.ok) throw new Error(`python.zip: HTTP ${r.status}`);
      return r.arrayBuffer();
    }),
  ]);
  py.unpackArchive(bundle, "zip", { extractDir: "/bundle" });
  return py.runPython(`
import os, sys
sys.path[:0] = ["/bundle/app", "/bundle/lib"]
os.chdir("/bundle/app")
import app as _module
_module.app.server.config["PROPAGATE_EXCEPTIONS"] = True  # real tracebacks
_module.app._generate_scripts_html = lambda: ""  # the page already has them

def _dispatch(body):
    r = _module.app.server.test_client().post(
        "/_dash-update-component", data=body, content_type="application/json")
    return r.status_code, r.get_data(as_text=True)
_dispatch
`);
})();

ready.then(
  () => postMessage({ type: "ready" }),
  (e) => postMessage({ type: "failed", error: String(e) }),
);

onmessage = async ({ data }) => {
  try {
    const result = (await ready)(data.body);
    const [status, body] = result.toJs();
    result.destroy();
    postMessage({ type: "result", id: data.id, status, body });
  } catch (e) {
    postMessage({ type: "result", id: data.id, status: 500, body: String(e) });
  }
};
"""

BRIDGE_JS = r"""
(() => {
  const worker = new Worker("./worker.js");
  const pending = new Map();
  let nextId = 0;
  let failure = null;
  const json = (body, status = 200) => new Response(status === 204 ? null : body, {
    status, headers: { "Content-Type": "application/json" },
  });

  const badge = document.createElement("div");
  badge.setAttribute("role", "status");
  badge.textContent = "Starting Python in your browser\u2026";
  badge.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:9999;padding:8px 14px;" +
    "border-radius:8px;background:#222;color:#fff;font:14px system-ui,sans-serif";
  addEventListener("DOMContentLoaded", () => document.body.append(badge));

  const fail = (error) => {
    failure = error;
    console.error(error);
    badge.textContent = "Python failed to start. Reload the page to try again.";
    badge.style.background = "#a11";
    for (const resolve of pending.values()) resolve(json(JSON.stringify({ error }), 500));
    pending.clear();
  };
  worker.onerror = (e) => fail(e.message || "worker failed to load");
  worker.onmessage = ({ data }) => {
    if (data.type === "ready") badge.remove();
    else if (data.type === "failed") fail(data.error);
    else {
      if (data.status >= 400) console.error(data.body);
      pending.get(data.id)?.(json(data.body, data.status));
      pending.delete(data.id);
    }
  };

  const realFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const url = typeof input === "string" ? input : input.url ?? String(input);
    const endpoint = url.split("?")[0].split("/").pop();
    if (endpoint === "_dash-layout") return realFetch("./layout.json");
    if (endpoint === "_dash-dependencies") return realFetch("./dependencies.json");
    if (endpoint !== "_dash-update-component") return realFetch(input, init);
    if (failure) return Promise.resolve(json(JSON.stringify({ error: failure }), 500));
    return new Promise((resolve) => {
      const id = nextId++;
      pending.set(id, resolve);
      worker.postMessage({ id, body: init.body });
    });
  };
})();
"""


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


def copy_app(src, target):
    target.mkdir(parents=True)
    for f in src.iterdir():
        if f.is_file() and f.suffix in APP_SUFFIXES:
            shutil.copy(f, target / f.name)
    if (src / "assets").is_dir():
        shutil.copytree(src / "assets", target / "assets")


def export_page(app_dir, out):
    """Render the app's index page, layout and JavaScript to files."""
    sys.path.insert(0, str(app_dir))
    dash_app = importlib.import_module("app").app
    client = dash_app.server.test_client()

    def get(url):
        response = client.get(url)
        if response.status_code != 200:
            raise SystemExit(f"{url} returned {response.status_code}")
        return response.get_data()

    page = get("/").decode("utf-8")
    write(out / "layout.json", get("/_dash-layout"))
    write(out / "dependencies.json", get("/_dash-dependencies"))

    # Everything the page links to, plus the chunks Dash loads on demand.
    for url in set(re.findall(r'(?:src|href)="(/[^"]+)"', page)):
        write(out / url.split("?")[0].lstrip("/"), get(url))
    for namespace, paths in dash_app.registered_paths.items():
        for path in paths:
            if not path.endswith(".map"):
                url = f"/_dash-component-suites/{namespace}/{path}"
                write(out / url.lstrip("/"), get(url))

    # Relative URLs, so the site works under https://user.github.io/repo/.
    page = re.sub(r'(src|href)="/', r'\1="./', page)
    page = page.replace(r'"requests_pathname_prefix":"\u002f"',
                        r'"requests_pathname_prefix":"./"')
    if '"requests_pathname_prefix":"./"' not in page:
        raise SystemExit("Could not set the page's path prefix (did Dash change?)")
    page = page.replace("<head>", '<head>\n        <script src="./bridge.js"></script>', 1)
    write(out / "index.html", page)
    write(out / "bridge.js", BRIDGE_JS)
    write(out / "worker.js", WORKER_JS)
    write(out / ".nojekyll", "")  # GitHub Pages otherwise drops _dash-* folders


def dependencies(name, seen=None):
    """Installed distributions needed by `name`, itself included."""
    from packaging.requirements import Requirement
    seen = {} if seen is None else seen
    key = re.sub(r"[-_.]+", "-", name).lower()
    if key in seen or key in SKIP_PACKAGES:
        return seen
    dist = seen[key] = metadata.distribution(name)
    for line in dist.requires or []:
        req = Requirement(line)
        if req.marker is None or req.marker.evaluate({"extra": ""}):
            dependencies(req.name, seen)
    return seen


def bundle_python(work, out):
    """python.zip: the app plus Dash and its dependencies."""
    lib = work / "lib"
    for dist in dependencies("dash").values():
        for f in dist.files or []:
            if ".." in f.parts or f.suffix in SKIP_SUFFIXES or "__pycache__" in f.parts:
                continue
            target = lib / f
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f.locate(), target)
    if sys.version_info[:2] == PYODIDE_PYTHON:
        # Ship bytecode instead of source: half the download, faster start.
        compileall.compile_dir(lib, quiet=2, legacy=True, stripdir=work, prependdir="/bundle",
                               invalidation_mode=PycInvalidationMode.UNCHECKED_HASH)
        for f in lib.rglob("*.py"):
            if f.with_suffix(".pyc").exists():
                f.unlink()
    with zipfile.ZipFile(out / "python.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(work.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(work))


def add_pyodide(out):
    with urllib.request.urlopen(PYODIDE_URL) as response:
        data = response.read()
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != PYODIDE_SHA512:
        raise SystemExit("Pyodide download does not match its expected checksum")
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for name in PYODIDE_FILES:
            write(out / "pyodide" / name, tar.extractfile(f"package/{name}").read())


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("src", type=Path, help="flat folder holding app.py")
    parser.add_argument("out", type=Path, help="output folder (replaced)")
    args = parser.parse_args()
    src, out = args.src.resolve(), args.out.resolve()
    if not (src / "app.py").is_file():
        parser.error(f"no app.py in {src}")
    if out == src or out in src.parents:
        parser.error("OUT would overwrite SRC")
    if out.exists() and any(out.iterdir()) and not (out / "bridge.js").exists():
        parser.error(f"{out} exists and isn't an earlier export")
    shutil.rmtree(out, ignore_errors=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        copy_app(src, work / "app")
        sys.dont_write_bytecode = True
        export_page(work / "app", out)
        bundle_python(work, out)
    add_pyodide(out)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{out}: {size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
