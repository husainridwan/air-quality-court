FROM apache/airflow:3.4.1

# The pipeline gets its own virtual environment, so its libraries and Airflow's never clash.
COPY pyproject.toml uv.lock /tmp/pipeline/
RUN cd /tmp/pipeline \
    && uv export --frozen --no-dev --group dbt --no-emit-project -o /tmp/requirements.txt \
    && uv venv /opt/airflow/pipeline-venv \
    && VIRTUAL_ENV=/opt/airflow/pipeline-venv uv pip install -r /tmp/requirements.txt