from app.models import S3EventRecord


def queue_nexrad_ingest(record: S3EventRecord) -> None:
    """
    Placeholder ingest queue operation.
    Replace with Celery/RQ task enqueue and downstream parser.
    """
    _ = record
