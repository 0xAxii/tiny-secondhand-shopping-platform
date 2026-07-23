import ast
from pathlib import Path

PRODUCT_SOURCE = Path("app/features/products")


def test_product_production_uses_no_typing_cast() -> None:
    violations: list[str] = []
    for path in PRODUCT_SOURCE.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and (
                (isinstance(node.func, ast.Name) and node.func.id == "cast")
                or (isinstance(node.func, ast.Attribute) and node.func.attr == "cast")
            ):
                violations.append(f"{path}:{node.lineno}: cast call")
            if (
                isinstance(node, ast.ImportFrom)
                and node.module == "typing"
                and any(alias.name == "cast" for alias in node.names)
            ):
                violations.append(f"{path}:{node.lineno}: cast import")
    assert violations == []
