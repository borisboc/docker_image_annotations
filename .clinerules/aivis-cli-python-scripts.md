---
description: Rules for writing callable CLI python scripts (argparse, main(), default values in help).
author: AI-VISION
version: 1.0
category: "Language-Specific"
tags: ["python", "cli", "argparse", "script"]
globs: ["src/**/scripts/**/*.py"]
---

## Callable CLI python scripts

When writing a python file that is meant to be called as a CLI script :

- The scripts must be located inside the folder `PythonUtils`, which is bind mounted to several docker containers.
- Wrap the execution logic in a `main()` function, and call it under an `if __name__ == "__main__":` guard. The module must remain importable without side effects (no top-level business logic, no top-level logging configuration).
- Parse command line arguments with `argparse` (not manual `sys.argv` parsing, not hardcoded values).
- Define a dedicated `parse_args() -> argparse.Namespace` function that builds the `ArgumentParser` and returns `parser.parse_args()`.
- Every user-tunable setting shall be exposed as an optional CLI argument (`--kebab-case`), with the previous hardcoded value used as `default`.
- Use explicit named constants for defaults (e.g. `DEFAULT_OUTPUT_FILE = Path(...)`) so the default values are defined once and readable at the top of the file.
- Use `formatter_class=argparse.ArgumentDefaultsHelpFormatter` on the parser so that `--help` automatically prints the default value of each argument.
- Type the arguments properly: `type=Path` for filesystem paths, `choices=[...]` for enumerated values (e.g. log levels).
- Keep argument `help` strings explicit and in english; defaults will be appended by the formatter.
- Validate the result: run `--help` to check the printed defaults, lint with `ruff check` / `ruff format --check`, and smoke-run the script (with a temp output file when it writes to disk) before considering the task done.