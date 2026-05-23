"""
Repository package — thin data-access layer.

Each module exposes plain async functions that accept a SQLAlchemy
`AsyncSession` and return ORM objects.  No business logic lives here;
validation and orchestration belong in `app/usecases/`.
"""
