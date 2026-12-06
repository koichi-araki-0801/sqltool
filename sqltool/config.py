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


def _bool(d: dict, key: str, where: str, path: Path) -> bool:
    v = d.get(key, False)
    if not isinstance(v, bool):
        raise ConfigError(f"{path.name} の {where} の {key} は true か false で書いてください")
    return v


def _servers(data: dict, key: str, path: Path) -> list[Server]:
    items = data.get(key, [])
    if not isinstance(items, list):
        raise ConfigError(f"{path.name} の {key} は配列で書いてください")
    out = []
    for i, d in enumerate(items):
        where = f"{key}[{i}]"
        if not isinstance(d, dict):
            raise ConfigError(f"{path.name} の {where} はオブジェクトで書いてください")
        server = d.get("server")
        if not isinstance(server, str) or not server.strip():
            raise ConfigError(f"{path.name} の {where} に server（空でない文字列）がありません")
        out.append(Server(
            server=server,
            production=_bool(d, "production", where, path),
            trust_server_certificate=_bool(d, "trust_server_certificate", where, path),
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
        raise ConfigError(f"{path.name} の形が正しくありません（最上位はオブジェクト）")
    rows = data.get("large_table_rows", 1000000)
    if isinstance(rows, bool) or not isinstance(rows, int) or rows <= 0:
        raise ConfigError(f"{path.name} の large_table_rows は正の整数で書いてください")
    return AppConfig(
        sources=_servers(data, "sources", path),
        targets=_servers(data, "targets", path),
        large_table_rows=rows,
    )
