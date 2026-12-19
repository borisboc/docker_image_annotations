---
description: Generic rules for python language, and AI-VISION specific tates.
author: AI-VISION
version: 1.0
category: "Language-Specific"
tags: ["python", "coding", "uv", "pydantic", "ruff", "fastapi", "pytest", "sqlachemy"]
globs: ["**/*.py", "pyproject.toml"]
---

- Except if expressively asked, write code and comments in english, even if documentation and chats may be in french.
- Use Python 3.11+ (preferred version is 3.13) ; the python version is likely pinned with uv (see file .python-version) 
- Follow PEP 8 style guide
- Add full type annotations (PEP 695 type parameter syntax for generics)
- Use future annotations for forward refs
- Use uv for package management and virtual environments
- Apply ruff check and ruff format; configure in pyproject.toml
- Use Pydantic v2 with model validators for complex validation logic
- Use SQLAlchemy 2.0 with async session for database access (if database is in use)
- Apply FastAPI for REST APIs; grpc for internal service communication (if REST APIs is in use)
- Write pytest with parametrize for comprehensive test coverage
- Use rich for beautiful CLI output and traceback rendering
- Keep all generated code production-ready and strongly typed where applicable
- Prefer small focused files and functions over large mixed-responsibility modules
- Match existing project conventions before introducing new patterns
- Include meaningful tests for business-critical behavior
- Use explicit naming for modules, services, and handlers
- Keep side effects isolated and observable with logs/metrics
- Favor predictable dependency boundaries and clear ownership
- Document trade-offs for non-obvious implementation choices
- Avoid leaking secrets in logs or error responses
