from sqltool.names import parse_name, unbracket, quote, like_prefix, ObjName
import pytest

def test_parse_three_part():
    assert parse_name("TrustDB.dbo.usp_Fee") == ObjName("TrustDB", "dbo", "usp_Fee")

def test_parse_bracketed_dot():
    assert parse_name("[My.DB].[dbo].[t]") == ObjName("My.DB", "dbo", "t")

def test_parse_escaped_bracket_and_space():
    assert parse_name("[x y].dbo.[a]]b]") == ObjName("x y", "dbo", "a]b")

def test_parse_default_schema():
    assert parse_name("TrustDB..t") == ObjName("TrustDB", "dbo", "t")


def test_parse_rejects_two_parts():
    msg = "名前は DB.スキーマ.オブジェクト で書いてください（スキーマを省くときは DB..オブジェクト）"
    with pytest.raises(ValueError) as e:
        parse_name("TrustDB.t")
    assert str(e.value) == msg

def test_parse_rejects_one_part():
    with pytest.raises(ValueError, match="DB.スキーマ.オブジェクト"):
        parse_name("usp_Fee")

def test_parse_rejects_empty():
    with pytest.raises(ValueError, match="DB.スキーマ.オブジェクト"):
        parse_name("")

def test_unbracket_matches_spike():
    assert unbracket("[TrustDB].[dbo].[usp_Fee]") == "TrustDB.dbo.usp_Fee"

def test_quote():
    assert quote("a]b") == "[a]]b]"

def test_like_prefix():
    assert like_prefix("Fee_") == "Fee[_]%"
    assert like_prefix("50%[x") == "50[%][[]x%"

def test_three_part_and_file_stem():
    o = ObjName("売上DB", "dbo", "顧客:一覧")
    assert o.three_part() == "[売上DB].[dbo].[顧客:一覧]"
    assert o.file_stem() == "売上DB.dbo.顧客_一覧"
    assert o.two_part() == "[dbo].[顧客:一覧]"
    assert o.display() == "売上DB.dbo.顧客:一覧"

@pytest.mark.parametrize("s", ["[a.dbo.t", "a.b.c.d", ".dbo.t", "db.[].t", "db.dbo.[]", "[]"])
def test_parse_rejects_malformed(s):
    with pytest.raises(ValueError, match="DB.スキーマ.オブジェクト"):
        parse_name(s)

def test_parse_strips_unbracketed_whitespace():
    assert parse_name("  TrustDB . dbo . t ") == ObjName("TrustDB", "dbo", "t")

def test_parse_keeps_bracketed_whitespace():
    assert parse_name("[ x ].dbo.t") == ObjName(" x ", "dbo", "t")

def test_unbracket_escaped_bracket():
    assert unbracket("[a]]b].[dbo]") == "a]b.dbo"
