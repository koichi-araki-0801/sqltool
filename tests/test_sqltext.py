from sqltool import sqltext


def test_split_go_variants():
    sql = "a\nGO\nb\r\n go \r\nc\n GO\nd\nGO;\ne\nGO 2\nf\n\nGO\n\n"
    assert sqltext.split_batches(sql) == ["a", "b", "c", "d\nGO;\ne\nGO 2\nf"]


def test_split_drops_empty_and_keeps_indent():
    assert sqltext.split_batches("GO\n\nGO\n  x\n    y\nGO") == ["  x\n    y"]


def test_compare_ignores_trailing_space_and_crlf():
    assert sqltext.compare("a  \r\nb\r\n\r\n", "a\nb") == "同じ"
    assert sqltext.compare("a\nb", "a\nc") == "違う"


def test_compare_new():
    assert sqltext.compare("a", None) == "新規"


def test_diff_lines_marks():
    assert sqltext.diff_lines("a\nb\n", "a\nc\n") == ["  a", "- b", "+ c"]


def test_split_trims_whitespace_only_lines():
    assert sqltext.split_batches("GO\n   \nx\n \t\nGO") == ["x"]
    assert sqltext.split_batches("  \n  a\n  \nb\n \nGO") == ["  a\n  \nb"]


def test_split_without_trailing_go_and_empty():
    assert sqltext.split_batches("a\nGO\nb") == ["a", "b"]
    assert sqltext.split_batches("") == []


def test_split_tab_surrounded_go():
    assert sqltext.split_batches("a\n\tGO\t\nb") == ["a", "b"]


def test_diff_lines_empty_and_identical():
    assert sqltext.diff_lines("", "x") == ["+ x"]
    assert sqltext.diff_lines("x", "") == ["- x"]
    assert sqltext.diff_lines("a\nb", "a\nb") == ["  a", "  b"]


def test_diff_lines_no_hint_lines():
    out = sqltext.diff_lines("select abcdef", "select abcdeg")
    assert out == ["- select abcdef", "+ select abcdeg"]
