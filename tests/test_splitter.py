from sqlguard.splitter import split_statements, strip_comments


def test_divide_por_punto_y_coma_con_lineas():
    stmts = split_statements("SELECT 1;\n\nSELECT 2;\nSELECT 3")
    assert [s.line for s in stmts] == [1, 3, 4]
    assert stmts[2].text == "SELECT 3"


def test_respeta_cadenas_y_comentarios():
    sql = "INSERT INTO t VALUES ('a;b', 'it''s');\n-- comentario; con punto y coma\nSELECT 2;"
    stmts = split_statements(sql)
    assert len(stmts) == 2
    assert "'a;b'" in stmts[0].text


def test_bloques_dollar_quote():
    sql = "CREATE FUNCTION f() AS $body$ BEGIN DELETE FROM x; END; $body$ LANGUAGE plpgsql;\nSELECT 1;"
    stmts = split_statements(sql)
    assert len(stmts) == 2
    assert stmts[1].line == 2


def test_supresion_en_linea_previa_y_final():
    sql = "-- sqlguard: ignore SG001, SG003\nDROP TABLE a;\nDELETE FROM b; -- sqlguard: ignore\nDROP TABLE c;"
    a, b, c = split_statements(sql)
    assert a.is_ignored("SG001") and a.is_ignored("SG003") and not a.is_ignored("SG002")
    assert b.ignore_all
    assert not c.ignored and not c.ignore_all


def test_strip_comments_conserva_literales():
    assert strip_comments("SELECT '--no' -- si\n/* x */ FROM t").split() == ["SELECT", "'--no'", "FROM", "t"]


def test_solo_comentarios_no_genera_sentencias():
    assert split_statements("-- nada\n/* tampoco */\n") == []
