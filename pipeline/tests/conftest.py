import pytest
from src.provenance_pipeline.storage.postgres_store import get_connection


@pytest.fixture
def db_conn():
    conn = get_connection()
    yield conn
    conn.rollback()  
    conn.close()


@pytest.fixture
def cleanup_dataset():
    """
    Give tests a way to register an external_id for cleanup,
    so test data never lingers in the database after a test run.
    """
    created_ids = []

    def _register(external_id: str):
        created_ids.append(external_id)

    yield _register

    from src.provenance_pipeline.storage.postgres_store import get_connection
    conn = get_connection()
    with conn.cursor() as cur:
        for external_id in created_ids:
            cur.execute(
                """
                DELETE FROM dataset_versions
                WHERE dataset_id = (SELECT id FROM datasets WHERE external_id = %s);
                """,
                (external_id,),
            )
            cur.execute("DELETE FROM datasets WHERE external_id = %s;", (external_id,))
    conn.commit()
    conn.close()


@pytest.fixture(autouse=True)
def cleanup_test_runs():
    """Remove pipeline_runs (and their results) created during a test."""
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT COALESCE(MAX(id), 0) FROM pipeline_runs;")
        baseline = cur.fetchone()[0]
    conn.commit()
    conn.close()

    yield

    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM check_results WHERE run_id > %s;", (baseline,))
        cur.execute("DELETE FROM pipeline_runs WHERE id > %s;", (baseline,))
    conn.commit()
    conn.close()