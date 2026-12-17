"""Run the background worker: python -m app.jobs"""

from app.core.logs import configure_logs
from app.jobs.example import ping
from app.jobs.runner import create_worker, job

JOBS = [job(ping)]


if __name__ == "__main__":
    configure_logs()
    create_worker(JOBS).run()
