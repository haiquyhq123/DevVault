import sys

import pytest

from devvault.hotpatch import install, restore


@pytest.fixture
def lib_module(tmp_path, monkeypatch):
    (tmp_path / "lib.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    sys.modules.pop("lib", None)
    yield "lib"
    sys.modules.pop("lib", None)


def test_install_changes_already_imported_reference(lib_module):
    import lib
    from lib import add

    assert add(2, 3) == 5

    def new_add(a, b):
        return a * b

    old_code = install("lib", "add", new_add)

    assert add(2, 3) == 6
    assert lib.add(2, 3) == 6
    assert add.__code__ is new_add.__code__
    assert old_code is not add.__code__


def test_restore_context_manager_restores_old_code(lib_module):
    from lib import add

    def new_add(a, b):
        return a * b

    with restore("lib", "add"):
        install("lib", "add", new_add)
        assert add(2, 3) == 6

    assert add(2, 3) == 5


def test_install_rejects_changed_argument_count(lib_module):
    from lib import add

    def new_add(a):
        return a

    with pytest.raises(ValueError, match="argument count"):
        install("lib", "add", new_add)

    assert add(2, 3) == 5


def test_install_rejects_changed_closure(lib_module):
    from lib import add

    factor = 10

    def new_add(a, b):
        return (a + b) * factor

    with pytest.raises(ValueError, match="closure"):
        install("lib", "add", new_add)

    assert add(2, 3) == 5


def test_install_rejects_non_function_new_func(lib_module):
    from lib import add

    class Callable:
        def __call__(self, a, b):
            return a * b

    with pytest.raises(TypeError, match="plain Python function"):
        install("lib", "add", Callable())

    assert add(2, 3) == 5


def test_install_copies_new_defaults(tmp_path, monkeypatch):
    (tmp_path / "greetlib.py").write_text(
        'def greet(name, greeting="hi"):\n    return f"{greeting} {name}"\n',
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    sys.modules.pop("greetlib", None)
    try:
        from greetlib import greet

        def new_greet(name, greeting="hello"):
            return f"{greeting} {name}"

        install("greetlib", "greet", new_greet)
        assert greet("Ada") == "hello Ada"
    finally:
        sys.modules.pop("greetlib", None)
