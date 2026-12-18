"""Run the background worker: python -m app.jobs"""

from app.core.logs import configure_logs
from app.jobs.consent import forget_guardian_addresses, send_guardian_request
from app.jobs.content import import_content
from app.jobs.deletion import delete_accounts
from app.jobs.example import ping
from app.jobs.runner import create_worker, every_hour, job

JOBS = [job(ping), job(send_guardian_request), job(import_content, timeout=300)]
SCHEDULED = [every_hour(forget_guardian_addresses), every_hour(delete_accounts)]


if __name__ == "__main__":
    configure_logs()
    create_worker(JOBS, scheduled=SCHEDULED).run()
