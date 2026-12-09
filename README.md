# DocVet

Ficha médica para veterinaria (Python + PostgreSQL + PySide6).

El plan de desarrollo está en [docs/PLAN.md](docs/PLAN.md).

## Puesta en marcha (desarrollo)

Requisitos: [uv](https://docs.astral.sh/uv/) y Docker Desktop.

1. Copiar `.env.example` como `.env` y cambiar la contraseña en las tres URLs y en `POSTGRES_PASSWORD`.
2. (Opcional) Copiar `config.example.toml` como `config.toml` para ajustar opciones sin secretos.
3. Levantar PostgreSQL (crea las bases `docvet` y `docvet_test`):
   ```
   docker compose up -d
   ```
4. Instalar dependencias y aplicar migraciones:
   ```
   uv sync
   uv run alembic upgrade head
   ```
5. Correr los tests:
   ```
   uv run pytest
   ```

`.env` y `config.toml` no se suben a git.
