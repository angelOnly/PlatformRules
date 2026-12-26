"""项目路径和旧版 YAML 的一次性导入校验。服务启动不读取旧令牌。"""
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BOOK = ROOT / "运营手册"
COMPILER = ROOT / "plugins/creatorbrain/skills/curate-creator-handbook/scripts/handbook.py"


@dataclass(frozen=True)
class Client:
    token: str
    groups: frozenset[str]


def load_clients(path: Path) -> list[Client]:
    import yaml

    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ValueError(f"无法读取 {path}，请核对只读挂载和 YAML 格式") from None
    clients = config.get("clients") if isinstance(config, dict) else None
    if not isinstance(clients, list) or not clients:
        raise ValueError("config.yml 需要非空的 clients 列表")
    result = []
    for pos, item in enumerate(clients, 1):
        if not isinstance(item, dict) or set(item) - {"token", "groups"}:
            raise ValueError(f"clients 第 {pos} 项只接受 token 和 groups")
        token = item.get("token")
        groups = item.get("groups", [])
        if not isinstance(token, str) or not token or not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError(f"clients 第 {pos} 项 token 须为非空且不含空格的 ASCII 字符串")
        if any(c.token == token for c in result):
            raise ValueError("每个客户端需使用独立的 token")
        if not isinstance(groups, list) or not all(isinstance(g, str) and g.strip() and g == g.strip() for g in groups):
            raise ValueError(f"clients 第 {pos} 项 groups 须为案例组名称列表")
        result.append(Client(token, frozenset(groups)))
    return result
