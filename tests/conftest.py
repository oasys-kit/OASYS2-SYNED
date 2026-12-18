import os
import importlib
import warnings

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy
import pytest


@pytest.fixture(scope="session", autouse=True)
def qapp():
    from AnyQt.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def make_widget(widget_name):
    """Instantiate a widget from its qualified name (module.Class)."""
    module_name, class_name = widget_name.rsplit(".", 1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # "subclassing of widget classes is deprecated"
        cls = getattr(importlib.import_module(module_name), class_name)
    return cls()


def assert_close(a, b, path="", rtol=1e-9, atol=1e-15):
    """Recursive comparison of to_dictionary() outputs, floats compared with a tolerance."""
    if isinstance(a, dict):
        assert isinstance(b, dict), "%s: %r != %r" % (path, a, b)
        assert list(a.keys()) == list(b.keys()), "%s: keys %s != %s" % (path, list(a), list(b))
        for k in a: assert_close(a[k], b[k], path + "." + k, rtol, atol)
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b), "%s: length %d != %d" % (path, len(a), len(b))
        for i, (x, y) in enumerate(zip(a, b)): assert_close(x, y, "%s[%d]" % (path, i), rtol, atol)
    elif isinstance(a, (float, numpy.floating)) or isinstance(b, (float, numpy.floating)):
        assert numpy.isclose(a, b, rtol=rtol, atol=atol), "%s: %r != %r" % (path, a, b)
    else:
        assert a == b, "%s: %r != %r" % (path, a, b)
