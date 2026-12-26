import json
import pytest
from sqltool.model import ConfigError, load_config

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

def test_load_production_flag(tmp_path):
    p = _write(tmp_path, json.dumps({
        "sources": [{"server": "SRV-DEV01"}],
        "targets": [{"server": "SRV-UAT01"}, {"server": "SRV-PRD01", "production": True}]}))
    assert load_config(p).targets[1].production is True

def test_trust_server_certificate(tmp_path):
    p = _write(tmp_path, json.dumps({
        "sources": [{"server": "A", "trust_server_certificate": True}], "targets": []}))
    assert load_config(p).sources[0].trust_server_certificate is True

def test_cascade_checked(tmp_path):
    p = _write(tmp_path, json.dumps({
        "sources": [], "targets": [{"server": "A"}, {"server": "B", "cascade_checked": True}]}))
    assert [s.cascade_checked for s in load_config(p).targets] == [False, True]

def test_config_ignores_legacy_large_table_rows(tmp_path):
    # 大きい表の機能は廃止した。古い appconfig.json に残っていても誤りにしない
    p = _write(tmp_path, json.dumps({"sources": [], "targets": [], "large_table_rows": 5}))
    c = load_config(p)
    assert not hasattr(c, "large_table_rows")

def test_missing_server_is_error(tmp_path):
    with pytest.raises(ConfigError, match="server"):
        load_config(_write(tmp_path, '{"sources":[{}]}'))

def test_broken_json_is_error(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "{"))

def test_missing_file_is_error(tmp_path):
    with pytest.raises(ConfigError, match="appconfig.json"):
        load_config(tmp_path / "appconfig.json")

@pytest.mark.parametrize("data, field", [
    ({"sources": {"server": "A"}}, "sources"),
    ({"sources": None}, "sources"),
    ({"targets": ["A"]}, "targets"),
    ({"sources": [{"server": ""}]}, "server"),
    ({"sources": [{"server": 1}]}, "server"),
    ({"sources": [{"server": "A", "trust_server_certificate": "false"}]}, "trust_server_certificate"),
    ({"targets": [{"server": "A", "production": "false"}]}, "production"),
    ({"targets": [{"server": "A", "cascade_checked": "true"}]}, "cascade_checked"),
])
def test_type_errors(tmp_path, data, field):
    with pytest.raises(ConfigError, match=field):
        load_config(_write(tmp_path, json.dumps(data)))

def test_top_level_array_is_error(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "[]"))

def test_missing_lists_are_empty(tmp_path):
    c = load_config(_write(tmp_path, "{}"))
    assert c.sources == [] and c.targets == []
