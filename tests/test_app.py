from streamlit.testing.v1 import AppTest


def start():
    app = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not app.exception
    assert not any("None" in m.value for m in app.markdown)  # Streamlit prints bare expressions
    return app


def test_sample_ledger():
    app = start()
    app.main.radio[0].set_value("Try sample data").run()
    assert not app.exception and not app.error
    assert app.metric[0].value == "1,206"
    assert int(app.metric[1].value) >= 6
    assert len(app.dataframe[0].value) == sum(int(m.value) for m in app.metric[1:4])

    app.multiselect[0].set_value(["High"]).run()
    assert set(app.dataframe[0].value["Priority"]) == {"High"}


def test_unmapped_columns_and_bad_limit():
    app = start()
    app.main.radio[0].set_value("Try sample data").run()
    vendor = next(s for s in app.selectbox if s.label == "Vendor or payee")
    vendor.set_value("(none)").run()
    assert not app.exception
    assert any("Not run: Needs a column for: vendor" in r for d in app.dataframe if "Result" in d.value for r in d.value["Result"])
    next(t for t in app.text_input if t.label == "Approval limits").set_value("lots").run()
    assert "lots" in app.error[0].value


def test_quick_check():
    app = start()
    app.sidebar.radio[0].set_value("Quick check").run()
    app.text_area[0].set_value("$1,234.56 on 2024-01-02").run()
    assert not app.exception
    assert "Not enough data: 1 " in app.info[0].value
    app.text_area[0].set_value("\n".join(str(2**i) for i in range(400))).run()
    assert not app.exception
    assert "No notable difference" in app.success[0].value
