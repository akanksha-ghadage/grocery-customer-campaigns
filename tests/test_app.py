"""Every page of the app opens without an error, with no AI key set."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


@pytest.mark.parametrize("page", ["what_to_do", "slipping", "campaigns", "ask", "how_it_works"])
def test_page_opens(page):
    script = Path(APP).read_text().replace("st.navigation([", f"{page}()\nst.stop()\nst.navigation([", 1).replace("__file__", repr(APP))
    app = AppTest.from_string(script, default_timeout=60).run()
    assert not app.exception and app.title


def test_ready_made_question_needs_no_ai():
    script = Path(APP).read_text().replace("st.navigation([", "ask()\nst.stop()\nst.navigation([", 1).replace("__file__", repr(APP))
    app = AppTest.from_string(script, default_timeout=60).run()
    app.button(key="N07").click().run()
    assert not app.exception and any("164,119.69" in m.value for m in app.markdown)
