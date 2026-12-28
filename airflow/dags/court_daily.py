"""The daily chain: get the raw files, transform, test with dbt, publish."""

from datetime import UTC, datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag

REPO = "https://github.com/husainridwan/air-quality-court.git"
PYTHON = "PYTHONPATH=src /opt/airflow/pipeline-venv/bin/python"
DBT = "/opt/airflow/pipeline-venv/bin/dbt"


def step(task_id: str, command: str, **options) -> BashOperator:
    return BashOperator(
        task_id=task_id, bash_command=f"cd /opt/project && {command}", **options
    )


@dag(
    dag_id="court_daily",
    schedule="0 16 * * *",
    start_date=datetime(2025, 1, 1, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=2),
    },
)
def court_daily():
    pull_raw = step(
        "pull_raw",
        (
            "tmp_dir=$(mktemp -d); "
            "trap 'rm -rf \"$tmp_dir\"' EXIT; "
            f'git clone --depth 1 --branch data {REPO} "$tmp_dir" && '
            f'{PYTHON} -m aqcourt.quality.freshness "$tmp_dir" && '
            "mkdir -p data/raw && "
            'cp -rn "$tmp_dir/forecast" "$tmp_dir/measurements" data/raw/'
        ),
        retries=6,  # late data: look again every 30 minutes, for 3 hours
        retry_delay=timedelta(minutes=30),
    )
    transform = step("transform", f"{PYTHON} -m aqcourt.transform.run")
    dbt_build = step(
        "dbt_build",
        f"mkdir -p data/warehouse && {DBT} build --project-dir dbt --profiles-dir dbt",
    )
    publish = step("publish", f"{PYTHON} -m aqcourt.publish.court")

    return pull_raw >> transform >> dbt_build >> publish


court_daily()
