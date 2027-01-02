"""Architectural guard tests enforcing strict Closed Layered Architecture."""

import ast
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent / "app"
FORBIDDEN_ROUTER_DB_CALLS = {
    "scalar",
    "scalars",
    "execute",
    "query",
    "add",
    "add_all",
    "delete",
    "commit",
    "flush",
    "refresh",
    "rollback",
}
FORBIDDEN_SERVICE_SQL_CALLS = {"scalar", "scalars", "execute", "query"}
FORBIDDEN_SERVICE_SQL_SYMBOLS = {"select", "delete", "update", "insert", "text"}


def _iter_layer_files(layer: str) -> list[Path]:
    return [
        f
        for f in sorted((APP_ROOT / layer).glob("*.py"))
        if f.name != "__init__.py"
    ]


def _extract_app_imports(tree: ast.AST) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app."):
            found.append((node.lineno, node.module))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("app."):
                    found.append((node.lineno, alias.name))
    return found


def test_routers_never_skip_service_layer_or_query_database() -> None:
    violations: list[str] = []
    for file_path in _iter_layer_files("routers"):
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("app.repositories"):
                    violations.append(
                        f"{file_path.name}:{node.lineno} imports {node.module}"
                    )
                if node.module.startswith("sqlalchemy") and node.module != "sqlalchemy.orm":
                    violations.append(
                        f"{file_path.name}:{node.lineno} imports {node.module}"
                    )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id in {"db", "session"}
                    and node.func.attr in FORBIDDEN_ROUTER_DB_CALLS
                ):
                    violations.append(
                        f"{file_path.name}:{node.lineno} calls {node.func.value.id}.{node.func.attr}()"
                    )
    assert violations == [], "Router closed-layer violations:\n" + "\n".join(violations)


def test_services_never_import_routers_or_run_raw_queries() -> None:
    violations: list[str] = []
    for file_path in _iter_layer_files("services"):
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("app.routers"):
                    violations.append(
                        f"{file_path.name}:{node.lineno} imports {node.module}"
                    )
                if node.module == "sqlalchemy":
                    bad = [
                        a.name
                        for a in node.names
                        if a.name in FORBIDDEN_SERVICE_SQL_SYMBOLS
                    ]
                    if bad:
                        violations.append(
                            f"{file_path.name}:{node.lineno} imports sqlalchemy {bad}"
                        )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id in {"db", "session"}
                    and node.func.attr in FORBIDDEN_SERVICE_SQL_CALLS
                ):
                    violations.append(
                        f"{file_path.name}:{node.lineno} calls {node.func.value.id}.{node.func.attr}()"
                    )
    assert violations == [], "Service closed-layer violations:\n" + "\n".join(violations)


def test_lower_layers_never_import_upward_and_zero_circular_imports() -> None:
    violations: list[str] = []
    graph: dict[str, set[str]] = {}

    for file_path in sorted(APP_ROOT.rglob("*.py")):
        rel = file_path.relative_to(APP_ROOT.parent).with_suffix("")
        mod_name = ".".join(rel.parts)
        layer = rel.parts[1] if len(rel.parts) > 2 else "root"
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        imports = _extract_app_imports(tree)
        graph[mod_name] = {m for _, m in imports}

        for lineno, target in imports:
            target_layer = target.split(".")[1] if len(target.split(".")) > 1 else ""
            if layer == "repositories" and target_layer in {"routers", "services"}:
                violations.append(f"{mod_name}:{lineno} -> {target}")
            if layer == "models" and target_layer in {"routers", "services", "repositories", "schemas"}:
                violations.append(f"{mod_name}:{lineno} -> {target}")
            if layer == "schemas" and target_layer in {"routers", "services", "repositories", "models"}:
                violations.append(f"{mod_name}:{lineno} -> {target}")

    cycles = [
        (a, b)
        for a, deps in graph.items()
        for b in deps
        if b in graph and a in graph[b] and a < b
    ]
    assert violations == [], "Upward layer import violations:\n" + "\n".join(violations)
    assert cycles == [], f"Circular imports detected: {cycles}"


def test_core_modules_never_run_raw_sql_queries() -> None:
    violations: list[str] = []
    for file_path in _iter_layer_files("core"):
        if file_path.name == "database.py":
            continue
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "sqlalchemy":
                bad = [
                    a.name
                    for a in node.names
                    if a.name in FORBIDDEN_SERVICE_SQL_SYMBOLS
                ]
                if bad:
                    violations.append(
                        f"{file_path.name}:{node.lineno} imports sqlalchemy {bad}"
                    )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id in {"db", "session"}
                    and node.func.attr in FORBIDDEN_ROUTER_DB_CALLS
                ):
                    violations.append(
                        f"{file_path.name}:{node.lineno} calls {node.func.value.id}.{node.func.attr}()"
                    )
    assert violations == [], "Core raw-DB violations:\n" + "\n".join(violations)
