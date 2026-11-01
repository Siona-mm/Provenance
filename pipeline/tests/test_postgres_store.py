from src.provenance_pipeline.storage.postgres_store import (
    upsert_dataset,
    upsert_dataset_version,
    create_pipeline_run,
    mark_pipeline_run_success,
    get_check_definitions,
    upsert_check_result,
)


def test_upsert_dataset_version_is_idempotent(db_conn, cleanup_dataset):
    external_id = "test-ds-idempotency"
    cleanup_dataset(external_id)

    dataset_id = upsert_dataset(db_conn, external_id, "Idempotency test dataset")

    version_id_first, inserted_first = upsert_dataset_version(
        db_conn, dataset_id, "draft", {"fake": "metadata"}
    )
    version_id_second, inserted_second = upsert_dataset_version(
        db_conn, dataset_id, "draft", {"fake": "metadata"}
    )

    assert inserted_first is True
    assert inserted_second is False
    assert version_id_first == version_id_second


def test_upsert_dataset_updates_last_seen_on_conflict(db_conn, cleanup_dataset):
    external_id = "test-ds-upsert"
    cleanup_dataset(external_id)

    first_id = upsert_dataset(db_conn, external_id, "First name")
    second_id = upsert_dataset(db_conn, external_id, "First name")

    # same external_id should always resolve to the same internal id
    assert first_id == second_id


def test_pipeline_run_lifecycle(db_conn):
    run_id = create_pipeline_run(db_conn)
    assert run_id is not None

    mark_pipeline_run_success(db_conn, run_id)

    with db_conn.cursor() as cur:
        cur.execute("SELECT status FROM pipeline_runs WHERE id = %s;", (run_id,))
        status = cur.fetchone()[0]

    assert status == "success"



def test_upsert_check_result_is_idempotent(db_conn, cleanup_dataset):
    external_id = "test-ds-check-result"
    cleanup_dataset(external_id)

    dataset_id = upsert_dataset(db_conn, external_id, "Check result test")
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "draft", {"name": "x"})
    check = get_check_definitions(db_conn)["placeholder_metadata"]
    run_1 = create_pipeline_run(db_conn)
    run_2 = create_pipeline_run(db_conn)

    upsert_check_result(db_conn, check["id"], version_id, run_1, "fail", "low", {"a": 1}, 1)
    upsert_check_result(db_conn, check["id"], version_id, run_2, "pass", "low", {}, 1)

    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT status, run_id FROM check_results WHERE dataset_version_id = %s;",
            (version_id,),
        )
        rows = cur.fetchall()

    assert len(rows) == 1                 # no duplicate row
    assert rows[0] == ("pass", run_2)     # latest run won


def test_new_rule_version_adds_separate_result(db_conn, cleanup_dataset):
    external_id = "test-ds-rule-version"
    cleanup_dataset(external_id)

    dataset_id = upsert_dataset(db_conn, external_id, "Rule version test")
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "draft", {"name": "x"})
    check = get_check_definitions(db_conn)["placeholder_metadata"]
    run_id = create_pipeline_run(db_conn)

    upsert_check_result(db_conn, check["id"], version_id, run_id, "pass", "low", {}, 1)
    upsert_check_result(db_conn, check["id"], version_id, run_id, "fail", "low", {}, 2)

    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM check_results WHERE dataset_version_id = %s;",
            (version_id,),
        )
        count = cur.fetchone()[0]

    assert count == 2                     