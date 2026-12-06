"""appconfig.json の読み込み。"""
import json
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass
class Server:
    server: str
    production: bool = False
    trust_server_certificate: bool = False


@dataclass
class AppConfig:
    sources: list[Server] = field(default_factory=list)
    targets: list[Server] = field(default_factory=list)
    large_table_rows: int = 1000000


def _servers(data: dict, key: str, path: Path) -> list[Server]:
    out = []
    for i, d in enumerate(data.get(key, [])):
        if not isinstance(d, dict) or not d.get("server"):
            raise ConfigError(f"{path.name} の {key}[{i}] に server がありません")
        out.append(Server(
            server=d["server"],
            production=bool(d.get("production", False)),
            trust_server_certificate=bool(d.get("trust_server_certificate", False)),
        ))
    return out


def load_config(path: Path) -> AppConfig:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise ConfigError(f"{path.name} を読めません: {e}") from e
    except ValueError as e:
        raise ConfigError(f"{path.name} の JSON が正しくありません: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} の形が正しくありません")
    return AppConfig(
        sources=_servers(data, "sources", path),
        targets=_servers(data, "targets", path),
        large_table_rows=int(data.get("large_table_rows", 1000000)),
    )
