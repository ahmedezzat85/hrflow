"""The real Support app plus one route that fails, for running under a real uvicorn process in tests."""
from app.config import Settings
from app.main import create_app


def app_factory():
    # No database is needed: the engine connects only when used.
    settings = Settings(environment="test", database_url="postgresql://nobody@127.0.0.1:9/none",
                        migration_database_url="", app_role="x")
    app = create_app(settings)

    @app.get("/api/fail")
    def fail():
        raise ValueError("made-up failure for jane.doe@example.com, Jane Example")

    return app
