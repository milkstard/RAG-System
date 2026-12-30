# Python style

Use the `python-expert` skill for general Python advice (clean code, error handling, testing,
performance). Where it differs from the rules below, these rules win.

- Target Python 3.10+, as set in `pyproject.toml`.
- Type hints: use built-in generics and unions (`list[str]`, `dict[str, int]`, `str | None`), not
  `List`, `Dict` or `Optional` from `typing`.
- Import `Iterator`, `Callable` and similar from `collections.abc`, not `typing`.
- Use `Any` from `typing` for "any type". The skill's example uses the builtin `any`, which is wrong.
- Dependencies go in `pyproject.toml`, not `requirements.txt`.
- Add docstrings and comments where they explain something the code doesn't. Skip them on obvious
  functions.
- Match the surrounding code, and don't restyle code unrelated to the task.

Before finishing a Python change, run `pytest` and `ruff check src tests`.
