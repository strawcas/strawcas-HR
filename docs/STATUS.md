# Strawcas HR — Status

The repository contains a React and Vite frontend scaffold and a Python backend scaffold in a uv workspace. The backend command prints a greeting, and the FastAPI application and ATS features are pending. Experiments in `labs/` are separate from the product.

The first build is awaiting its scope specification in `docs/PILOT.md`. The root npm commands, automated checks, and pre-commit hook described in `docs/PROCESS.md` are pending.

## Running the scaffolds

From the repository root in PowerShell, install the Python 3.13 workspace dependencies and run the backend command:

```powershell
uv sync
uv run --package backend backend
```

From the repository root, install the locked frontend dependencies and start Vite:

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```
