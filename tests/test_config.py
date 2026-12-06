import json
import pytest
from sqltool.config import load_config, ConfigError

def _write(tmp_path, text):
    p = tmp_path / "appconfig.json"
    p.write_text(text, encoding="utf-8")
    return p

def test_load_defaults(tmp_path):
    p = _write(tmp_path, json.dumps({"sources": [{"server": "A"}], "targets": [{"server": "B"}]}))
    c = load_config(p)
    assert c.sources[0].server == "A"
    assert c.sources[0].production is False
    assert c.sources[0].trust_server_certificate is False
    assert c.large_table_rows == 1000000

def test_load_production_flag(tmp_path):
    p = _write(tmp_path, json.dumps({
        "sources": [{"server": "SRV-DEV01"}],
        "targets": [{"server": "SRV-UAT01"}, {"server": "SRV-PRD01", "production": True}]}))
    assert load_config(p).targets[1].production is True

def test_trust_and_rows(tmp_path):
    p = _write(tmp_path, json.dumps({
        "sources": [{"server": "A", "trust_server_certificate": True}],
        "targets": [], "large_table_rows": 5}))
    c = load_config(p)
    assert c.sources[0].trust_server_certificate is True
    assert c.large_table_rows == 5

def test_missing_server_is_error(tmp_path):
    with pytest.raises(ConfigError, match="server"):
        load_config(_write(tmp_path, '{"sources":[{}]}'))

def test_broken_json_is_error(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "{"))

def test_missing_file_is_error(tmp_path):
    with pytest.raises(ConfigError, match="appconfig.json"):
        load_config(tmp_path / "appconfig.json")
