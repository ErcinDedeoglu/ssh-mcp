"""What a repository is built with, from its tracked paths and a few small files: manifests and their dependencies,
frameworks, tests, CI, containers, infrastructure, workspaces, submodules, docs and the agent setup (profile.json).

Every finding names its evidence (a manifest's dependency, a marker file), so a reader can check it. A manifest lists
at most DEPS_MAX dependencies, in its own order.
"""

import json
import os
from pathlib import Path
import re
import subprocess

try:
    import tomllib
except ImportError:  # Python before 3.11: a small reader for the arrays and tables a manifest uses
    tomllib = None

DEPS_MAX, LIST_MAX = 100, 100
MANIFESTS = {"package.json": "npm", "pyproject.toml": "python", "requirements.txt": "python", "setup.py": "python",
             "Pipfile": "python", "go.mod": "go", "Cargo.toml": "cargo", "Gemfile": "ruby", "pom.xml": "maven",
             "build.gradle": "gradle", "build.gradle.kts": "gradle", "composer.json": "composer",
             "pubspec.yaml": "dart", "mix.exs": "elixir", "Package.swift": "swift", "deno.json": "deno"}
FRAMEWORKS = {name: name for name in (
    "react", "vue", "svelte", "next", "nuxt", "vite", "express", "fastify", "electron", "remix", "astro", "nestjs",
    "jest", "vitest", "mocha", "playwright", "cypress", "storybook", "tailwindcss", "prisma", "django", "flask",
    "fastapi", "pytest", "celery", "pandas", "numpy", "torch", "tensorflow", "scikit-learn", "streamlit", "sqlalchemy",
    "pydantic", "langchain", "rails", "rspec", "laravel", "symfony", "phpunit", "flutter", "gin", "echo", "fiber",
    "actix-web", "axum", "rocket", "tokio", "bevy", "spring-boot", "junit", "ktor", "phoenix", "unity")}
FRAMEWORKS.update({"@angular/core": "angular", "@nestjs/core": "nestjs", "react-native": "react-native",
                   "@sveltejs/kit": "sveltekit", "expo": "expo", "@remix-run/react": "remix", "sklearn": "scikit-learn",
                   "github.com/gin-gonic/gin": "gin", "github.com/labstack/echo/v4": "echo", "github.com/gofiber/fiber/v2":
                   "fiber", "org.springframework.boot": "spring-boot", "junit-jupiter": "junit", "@playwright/test":
                   "playwright", "@storybook/react": "storybook", "@prisma/client": "prisma", "phpunit/phpunit": "phpunit",
                   "laravel/framework": "laravel", "symfony/framework-bundle": "symfony", "@tauri-apps/api": "tauri"})
MARKERS = {"next.config.js": "next", "next.config.mjs": "next", "next.config.ts": "next", "angular.json": "angular",
           "manage.py": "django", "nuxt.config.ts": "nuxt", "svelte.config.js": "svelte", "vite.config.ts": "vite",
           "vite.config.js": "vite", "jest.config.js": "jest", "jest.config.ts": "jest", "pytest.ini": "pytest",
           "conftest.py": "pytest", "playwright.config.ts": "playwright", "cypress.config.ts": "cypress",
           "tailwind.config.js": "tailwindcss", "project.godot": "godot"}
TEST_FRAMEWORKS = {"jest", "vitest", "mocha", "playwright", "cypress", "pytest", "rspec", "phpunit", "junit"}
TEST_DIRS = {"test", "tests", "__tests__", "spec", "e2e", "testing"}
TEST_FILE = re.compile(r"(^test_.*\.py$|_test\.(py|go|rb|exs?)$|\.(test|spec)\.[cm]?[jt]sx?$|_spec\.rb$|"
                       r"Tests?\.(java|kt|cs|swift)$)")
CI = re.compile(r"^(\.github/workflows/[^/]+\.ya?ml|\.gitlab-ci\.yml|\.circleci/config\.ya?ml|Jenkinsfile|"
                r"azure-pipelines\.ya?ml|bitbucket-pipelines\.yml|\.travis\.yml|\.buildkite/[^/]+\.ya?ml|"
                r"\.drone\.yml|\.woodpecker/[^/]+\.ya?ml|appveyor\.yml)$")
CONTAINER = re.compile(r"(^|/)(Dockerfile(\.[^/]+)?|[^/]+\.Dockerfile|Containerfile|(docker-)?compose(\.[^/]+)?\.ya?ml)$")
INFRA = {".tf": "terraform", "Chart.yaml": "helm", "kustomization.yaml": "kustomize", "Pulumi.yaml": "pulumi",
         "serverless.yml": "serverless", "cdk.json": "cdk", "template.yaml": "cloudformation", "ansible.cfg": "ansible",
         "skaffold.yaml": "skaffold", "fly.toml": "fly", "wrangler.toml": "cloudflare-workers", "vercel.json": "vercel"}
DOC_FILE = re.compile(r"^(README|CONTRIBUTING|CHANGELOG|ARCHITECTURE|SECURITY|CODE_OF_CONDUCT|HISTORY)(\.[A-Za-z]+)?$")
DOC_DIRS = {"docs", "doc", "documentation", "wiki"}
MONOREPO_MARKERS = ("nx.json", "turbo.json", "rush.json", "lerna.json", "pnpm-workspace.yaml", "go.work")


def read(root, path):
    try:
        return (Path(root) / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def toml(text):
    if tomllib:
        try:
            return tomllib.loads(text)
        except ValueError:
            return {}
    text = re.sub(r"=\s*\[(.*?)\]", lambda m: "= [" + m.group(1).replace("\n", " ") + "]", text, flags=re.S)
    data = table = {}
    for line in text.splitlines():  # [a.b] headers and `key = value` lines; an array's strings become a list
        m = re.match(r"\s*\[([^\[\]]+)\]\s*$", line)
        if m:
            table = data
            for part in m.group(1).split("."):
                table = table.setdefault(part.strip().strip('"'), {})
            continue
        m = re.match(r"\s*([A-Za-z0-9_.\"-]+)\s*=\s*(.*)$", line)
        if m:
            value = m.group(2)
            table[m.group(1).strip('"')] = (["".join(s) for s in re.findall(r"\"([^\"]+)\"|'([^']+)'", value)]
                                            if value.startswith("[") else value)
    return data


def names(items):
    """Package names out of requirement strings (`fastapi>=0.1`, `pydantic[email]`)."""
    found = (re.match(r"\s*([A-Za-z0-9@][A-Za-z0-9@._/-]*)", i) for i in items if isinstance(i, str))
    return [m.group(1) for m in found if m]


def dependencies(root, path, kind):
    text = read(root, path)
    try:
        if kind in ("npm", "composer", "deno"):
            data = json.loads(text)
            keys = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "require",
                    "require-dev", "imports")
            return [n for k in keys for n in (data.get(k) or {}) if isinstance(data.get(k), dict)]
    except ValueError:
        return []
    if path.endswith("pyproject.toml") or kind == "cargo" or path.endswith("Pipfile"):
        data = toml(text)
        project = data.get("project", {})
        found = names(project.get("dependencies", []))
        for group in (project.get("optional-dependencies") or {}).values():
            found += names(group)
        for group in (data.get("dependency-groups") or {}).values():
            found += names(g for g in group if isinstance(g, str))
        poetry = data.get("tool", {}).get("poetry", {})
        found += [k for k in poetry.get("dependencies", {}) if k != "python"]
        for key in ("dependencies", "dev-dependencies", "build-dependencies", "packages", "dev-packages"):
            if isinstance(data.get(key), dict):
                found += list(data[key])
        return found
    if kind == "python" and path.endswith("requirements.txt"):
        return names(line for line in text.splitlines() if line.strip() and not line.lstrip().startswith(("#", "-")))
    if kind == "go":
        return re.findall(r"^\s*(?:require\s+)?([a-z0-9.-]+\.[a-z]+/[^\s]+)\s+v", text, re.M)
    if kind == "ruby":
        return re.findall(r"^\s*gem\s+['\"]([^'\"]+)", text, re.M)
    if kind == "maven":
        return re.findall(r"<artifactId>([^<]+)</artifactId>", text)[1:]
    if kind == "gradle":
        return [f"{g}:{a}" if g else a for g, a in re.findall(r"['\"]([\w.-]+):([\w.-]+)(?::[^'\"]*)?['\"]", text)]
    if kind == "dart":
        m = re.search(r"^dependencies:\s*\n((?:[ \t]+.*\n?)*)", text, re.M)
        return re.findall(r"^[ \t]{2}([a-z0-9_]+):", m.group(1), re.M) if m else []
    return []


def unique(items):
    return list(dict.fromkeys(items))


def stack(root, paths):
    """manifests, dependencies, frameworks, tests, ci, containers, infra and docs of the tracked PATHS."""
    manifests = [{"path": p, "kind": MANIFESTS[p.rsplit("/", 1)[-1]]} for p in paths
                 if p.rsplit("/", 1)[-1] in MANIFESTS and "node_modules/" not in p]
    deps, frameworks = {}, {}
    for m in manifests:
        try:
            found = unique(n for n in dependencies(root, m["path"], m["kind"]) if isinstance(n, str))
        except (ValueError, AttributeError, TypeError, KeyError):  # a manifest of an odd shape: named, no deps
            found = []
        if found:
            deps[m["path"]] = found[:DEPS_MAX]
        for name in found:
            fw = FRAMEWORKS.get(name) or FRAMEWORKS.get(name.split(":")[-1])
            if fw and fw not in frameworks:
                frameworks[fw] = f"{m['path']} dependency"
    for p in paths:
        fw = MARKERS.get(p.rsplit("/", 1)[-1])
        if fw and fw not in frameworks:
            frameworks[fw] = p
    dirs, tests = set(), 0
    for p in paths:
        parts = p.split("/")
        found = [i for i, part in enumerate(parts[:-1]) if part in TEST_DIRS]
        for i in found:
            dirs.add("/".join(parts[:i + 1]))
        tests += bool(found) or bool(TEST_FILE.search(parts[-1]))
    infra = []
    for p in paths:
        folder, _, name = p.rpartition("/")
        kind = INFRA.get(name) or (INFRA[".tf"] if name.endswith(".tf") else None)
        if kind and {"path": (folder or ".") + "/", "kind": kind} not in infra:
            infra.append({"path": (folder or ".") + "/", "kind": kind})
    top = {p.split("/", 1)[0] for p in paths if "/" in p}
    docs = sorted([p for p in paths if "/" not in p and DOC_FILE.match(p)] + [d + "/" for d in top & DOC_DIRS])
    return {"manifests": manifests, "frameworks": [{"name": n, "evidence": e} for n, e in frameworks.items()],
            "dependencies": deps,
            "tests": {"dirs": sorted(d for d in dirs if not any(d.startswith(o + "/") for o in dirs))[:LIST_MAX],
                      "frameworks": [n for n in frameworks if n in TEST_FRAMEWORKS], "files": tests},
            "ci": [p for p in paths if CI.match(p)][:LIST_MAX],
            "containers": [p for p in paths if CONTAINER.search(p)][:LIST_MAX], "infra": infra[:LIST_MAX],
            "docs": docs[:LIST_MAX]}


def field(data, *keys):
    """data[k1][k2]... as a list, or [] where the shape is not what a workspace file has."""
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, list) else []


def loads(text):
    try:
        return json.loads(text or "{}")
    except ValueError:
        return {}


def workspaces(root, paths):
    """(monorepo, workspace globs) from the workspace files at the top of the tree."""
    package = loads(read(root, "package.json"))
    found = field(package, "workspaces") + field(package, "workspaces", "packages")
    found += field(loads(read(root, "lerna.json")), "packages")
    if "pnpm-workspace.yaml" in paths:
        found += re.findall(r"^\s*-\s*['\"]?([^'\"\n#]+?)['\"]?\s*$", read(root, "pnpm-workspace.yaml"), re.M)
    if "Cargo.toml" in paths:
        found += field(toml(read(root, "Cargo.toml")), "workspace", "members")
    if "go.work" in paths:
        found += re.findall(r"^\s*(?:use\s+)?(\./[^\s)]*)", read(root, "go.work"), re.M)
    found = unique(w for w in found if isinstance(w, str))
    return bool(found) or any(m in paths for m in MONOREPO_MARKERS), found[:LIST_MAX]


def submodules(root, strip):
    out = subprocess.run(["git", "-C", str(root), "config", "-f", ".gitmodules", "--get-regexp",
                          r"^submodule\..*\.(path|url)$"], capture_output=True, text=True).stdout
    found = {}
    for line in out.splitlines():
        key, _, value = line.partition(" ")
        name, field = key[len("submodule."):].rsplit(".", 1)
        found.setdefault(name, {})[field] = value
    return [{"path": s.get("path", n), "url": strip(s.get("url", ""))} for n, s in found.items()][:LIST_MAX]


def agent_setup(root, paths, settings):
    """The agent setup: AGENTS.md files, DSH roles and skills, rule guards, the kit's parts, Foundry's among them."""
    return {"agents_md": [p for p in paths if p.rsplit("/", 1)[-1] == "AGENTS.md"][:LIST_MAX],
            "roles": sorted(p.split("/")[2][:-3] for p in paths
                            if re.fullmatch(r"\.dsh/agents/[^/]+\.md", p))[:LIST_MAX],
            "skills": sorted(p.split("/")[2] for p in paths if re.fullmatch(r"\.agents/skills/[^/]+/SKILL\.md", p)),
            "rule_guards": settings.get("rule_guards", 0),
            "kit": {"lanes": os.path.isfile(os.path.join(root, "memory", "lanes", "lanes.json")),
                    "own_gates": settings.get("own_gates", 0)},
            "foundry": {"installed": os.path.isfile(os.path.join(root, "tooling", "agent-kit", "foundry", "dsh_roles.py"))}}
