from sqltool import model


def test_split_go_variants():
    sql = "a\nGO\nb\r\n go \r\nc\n GO\nd\nGO;\ne\nGO 2\nf\n\nGO\n\n"
    assert model.split_batches(sql) == ["a", "b", "c", "d\nGO;\ne\nGO 2\nf"]


def test_split_drops_empty_and_keeps_indent():
    assert model.split_batches("GO\n\nGO\n  x\n    y\nGO") == ["  x\n    y"]


def test_compare_ignores_trailing_space_and_crlf():
    assert model.compare_text("a  \r\nb\r\n\r\n", "a\nb") == "同じ"
    assert model.compare_text("a\nb", "a\nc") == "違う"


def test_compare_new():
    assert model.compare_text("a", None) == "新規"


def test_diff_lines_marks():
    assert model.diff_lines("a\nb\n", "a\nc\n") == ["  a", "- b", "+ c"]


def test_split_trims_whitespace_only_lines():
    assert model.split_batches("GO\n   \nx\n \t\nGO") == ["x"]
    assert model.split_batches("  \n  a\n  \nb\n \nGO") == ["  a\n  \nb"]


def test_split_without_trailing_go_and_empty():
    assert model.split_batches("a\nGO\nb") == ["a", "b"]
    assert model.split_batches("") == []


def test_split_tab_surrounded_go():
    assert model.split_batches("a\n\tGO\t\nb") == ["a", "b"]


def test_diff_lines_empty_and_identical():
    assert model.diff_lines("", "x") == ["+ x"]
    assert model.diff_lines("x", "") == ["- x"]
    assert model.diff_lines("a\nb", "a\nb") == ["  a", "  b"]


def test_diff_lines_no_hint_lines():
    out = model.diff_lines("select abcdef", "select abcdeg")
    assert out == ["- select abcdef", "+ select abcdeg"]
