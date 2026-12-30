import importlib
import inspect
import types
from collections.abc import Iterator
from contextlib import contextmanager


# Author: Le Hai Quy Bui
# Parameter:
# module_name: str - dotted module name such as "orders"
# qualname: str - function name inside the module, for example "apply_discount"
# Output:
# types.FunctionType - the function object stored at that name
# Description: _target imports the module and walks the dotted name to the
# function object. Hot-patching only supports plain functions, so classes,
# bound methods, and other objects raise a clear TypeError instead of a
# confusing AttributeError later.
def _target(module_name: str, qualname: str) -> types.FunctionType:
    module = importlib.import_module(module_name)
    target = module
    for part in qualname.split("."):
        target = getattr(target, part)
    if not isinstance(target, types.FunctionType):
        raise TypeError(
            f"{module_name}.{qualname} is not a plain function; "
            "hot-patching supports functions only"
        )
    return target


# Author: Le Hai Quy Bui
# Parameter:
# code: types.CodeType - a function's code object to describe
# Output:
# str - a short readable summary of the parameter list
# Description: _argument_summary turns code object argument fields into a
# short phrase used in validation errors, such as "2 positional, 1 keyword-only".
def _argument_summary(code: types.CodeType) -> str:
    parts = [f"{code.co_argcount} positional"]
    if code.co_kwonlyargcount:
        parts.append(f"{code.co_kwonlyargcount} keyword-only")
    if code.co_flags & inspect.CO_VARARGS:
        parts.append("*args")
    if code.co_flags & inspect.CO_VARKEYWORDS:
        parts.append("**kwargs")
    return ", ".join(parts)


# Author: Le Hai Quy Bui
# Parameter:
# old: types.CodeType - the code object currently on the real function
# new: types.CodeType - the code object from the notebook-defined function
# label: str - readable function name used in error messages
# Output:
# None - raises ValueError when the two code objects cannot be swapped safely
# Description: _validate_signature blocks changes that __code__ cannot carry:
# a different parameter list, different closure variables, or a different
# function kind (async/generator). The checks fail loudly before anything is
# assigned, so a bad edit leaves the original function untouched.
def _validate_signature(old: types.CodeType, new: types.CodeType, label: str) -> None:
    same_counts = (
        old.co_argcount,
        old.co_posonlyargcount,
        old.co_kwonlyargcount,
    ) == (
        new.co_argcount,
        new.co_posonlyargcount,
        new.co_kwonlyargcount,
    )
    varargs = inspect.CO_VARARGS | inspect.CO_VARKEYWORDS
    if not same_counts or (old.co_flags & varargs) != (new.co_flags & varargs):
        raise ValueError(
            f"cannot hot-patch {label}: argument count changed "
            f"(old: {_argument_summary(old)}; new: {_argument_summary(new)}). "
            "Keep the same parameters as the original function."
        )
    if old.co_freevars != new.co_freevars:
        raise ValueError(
            f"cannot hot-patch {label}: closure variables changed "
            f"(old: {old.co_freevars or 'none'}; new: {new.co_freevars or 'none'}). "
            "Notebook cells cannot capture outer variables; "
            "pass values as function arguments instead."
        )
    kinds = inspect.CO_GENERATOR | inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR
    if (old.co_flags & kinds) != (new.co_flags & kinds):
        raise ValueError(
            f"cannot hot-patch {label}: function kind changed "
            "(for example def vs async def or adding yield)."
        )


# Author: Le Hai Quy Bui
# Parameter:
# module_name: str - dotted module name such as "orders"
# qualname: str - function name inside the module
# new_func: function - function defined in the notebook, usually the edited cell
# Output:
# types.CodeType - the old code object, kept so it can be restored later
# Description: install replaces the real function's code in place. Because the
# function object itself does not change, every existing reference (including
# "from orders import process_order") sees the new behavior. The new defaults
# and keyword-only defaults are copied too; globals are not, so the new code
# runs with the module's globals. Incompatible edits raise ValueError.
def install(module_name: str, qualname: str, new_func) -> types.CodeType:
    """Replace the code of module_name.qualname with new_func's code, in place."""
    target = _target(module_name, qualname)
    if not isinstance(new_func, types.FunctionType):
        raise TypeError(
            "new_func must be a plain Python function defined with def "
            f"(got {type(new_func).__name__})"
        )
    label = f"{module_name}.{qualname}"
    old_code = target.__code__
    _validate_signature(old_code, new_func.__code__, label)
    target.__code__ = new_func.__code__
    target.__defaults__ = new_func.__defaults__
    target.__kwdefaults__ = new_func.__kwdefaults__
    return old_code


# Author: Le Hai Quy Bui
# Parameter:
# module_name: str - dotted module name such as "orders"
# qualname: str - function name inside the module
# Output:
# Iterator[types.FunctionType] - yields the real function for use inside the block
# Description: restore is a context manager for safe experiments. It saves
# the code and defaults before the block and puts them back when the block
# ends, even if an exception happens. Use it around install(), for example:
#     with restore("orders", "apply_discount"):
#         install("orders", "apply_discount", new_apply_discount)
#         ...
@contextmanager
def restore(module_name: str, qualname: str) -> Iterator[types.FunctionType]:
    target = _target(module_name, qualname)
    old_code = target.__code__
    old_defaults = target.__defaults__
    old_kwdefaults = target.__kwdefaults__
    try:
        yield target
    finally:
        target.__code__ = old_code
        target.__defaults__ = old_defaults
        target.__kwdefaults__ = old_kwdefaults
