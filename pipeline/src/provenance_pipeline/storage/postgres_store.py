import psycopg2
import psycopg2.extras
from src.provenance_pipeline.config import DATABASE_URL

def get_connection():
    return psycopg2.connect(DATABASE_URL)


def upsert_dataset(conn, external_id: str, name: str | None) -> int:

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO datasets(external_id, name)
            VALUES (%s, %s)
            ON CONFLICT (external_id)
            DO UPDATE SET last_seen_at = now()
            RETURNING id;
            """,
            (external_id, name),
        )
        dataset_id = cur.fetchone()[0]
    conn.commit()
    return dataset_id


def upsert_dataset_version(conn, dataset_id: int, version_label: str, raw_metadata: dict) -> tuple[int, bool]:

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id FROM dataset_versions
            WHERE dataset_id=%s AND version_label=%s;
            """,
            (dataset_id, version_label),
        )
        existing  = cur.fetchone()

        if existing:
            return existing[0], False

        cur.execute(
            """
            INSERT INTO dataset_versions (dataset_id, version_label, raw_metadata)
            VALUES (%s, %s, %s)
            RETURNING id;
            """,
            (dataset_id, version_label,  psycopg2.extras.Json(raw_metadata)),
        )
        version_id = cur.fetchone()[0]

    conn.commit()
    return version_id, True


def create_pipeline_run(conn) -> int:

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO pipeline_runs (status)
            VALUES ('running')
            RETURNING id;
            """
        )
        run_id = cur.fetchone()[0]
    
    conn.commit()
    return run_id

def mark_pipeline_run_success(conn, run_id: int) -> None:

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE pipeline_runs
            SET status = 'success', finished_at = now()
            WHERE id = %s;
            """,
            (run_id,),
        )
    conn.commit()


def mark_pipeline_run_failed(conn, run_id: int) -> None:

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE pipeline_runs
            SET status = 'failed', finished_at = now()
            WHERE id = %s;
            """,
            (run_id,),
        )
    conn.commit()


def get_dataset_versions(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT dv.id, d.external_id, dv.version_label, dv.raw_metadata
            FROM dataset_versions
            JOIN datasets d on d.id = dv.dataset_id
            ORDER BY d.external_id, dv.version_label;
            """
        )
        rows = cur.fetchall()

    return[
        {
            "id": row[0],
            "external_id": row[1],
            "version_label": row[2],
            "raw_metadata": row[3],
        }
        for row in rows
    ]



def get_check_definitions(conn) -> dict[str, dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, name, default_severity, rule_version
            FROM checks;
            """
        )
        rows = cur.fetchall()

    return {
        row[1]: {"id": row[0], "default_severity": row[2], "rule_version": row[3]}
        for row in rows
    }


def upsert_check_result(
        conn,
        check_id: int,
        dataset_version_id: int,
        run_id: int,
        status: str,
        severity: str,
        evidence: dict,
        rule_version: int,
        recording_id: int | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
             """
            INSERT INTO check_results
                (check_id, dataset_version_id, recording_id, run_id,
                 status, severity, evidence, rule_version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT ON CONSTRAINT uq_check_results_target
            DO UPDATE SET
                run_id = EXCLUDED.run_id,
                status = EXCLUDED.status,
                severity = EXCLUDED.severity,
                evidence = EXCLUDED.evidence,
                created_at = now();
            """,
            (
                check_id,
                dataset_version_id,
                recording_id,
                run_id,
                status,
                severity,
                psycopg2.extras.Json(evidence),
                rule_version,
            ),
        )
        
    conn.commit()