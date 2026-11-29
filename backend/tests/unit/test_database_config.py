from sqlalchemy import create_engine

from app.core.database import engine_connect_args


def test_pooled_runtime_engine_disables_server_side_prepared_statements():
    url = "postgresql+psycopg://user:password@pooler.example:6543/postgres"
    args = engine_connect_args(url)
    assert args == {"prepare_threshold": None}
    engine = create_engine(url, connect_args=args)
    assert engine.dialect.name == "postgresql"
    engine.dispose()


def test_sqlite_runtime_engine_keeps_thread_check_disabled():
    assert engine_connect_args("sqlite:///offertrust.sqlite3") == {"check_same_thread": False}
