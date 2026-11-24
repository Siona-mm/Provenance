from src.provenance_pipeline.bids import find_recordings
from src.provenance_pipeline.storage.postgres_store import get_connection, upsert_recordings


def run() -> dict:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT dataset_version_id FROM dataset_file_listings ORDER BY 1;")
            version_ids = [row[0] for row in cur.fetchall()]

        stored = without_subject = 0
        for index, version_id in enumerate(version_ids, start=1):
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT listing FROM dataset_file_listings WHERE dataset_version_id = %s;",
                    (version_id,),
                )
                listing = cur.fetchone()[0]
            s, w = upsert_recordings(conn, version_id, find_recordings(listing))
            stored += s
            without_subject += w
            if index % 100 == 0 or index == len(version_ids):
                print(f"  {index}/{len(version_ids)}")

        print(f"Rebuilt recordings for {len(version_ids)} versions: "
              f"{stored} stored, {without_subject} without a subject folder")
        return {"versions": len(version_ids), "stored": stored, "without_subject": without_subject}
    finally:
        conn.close()


if __name__ == "__main__":
    run()