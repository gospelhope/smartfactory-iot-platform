# SmartFactory IoT Platform

A cost-conscious AWS architecture for streaming factory telemetry, maintaining current sensor state, and processing historical data for analytics.

## Fleet-scale architecture

The newer [fleet-scale implementation](fleet-scale/README.md) extends the earlier 10,000-sensor design toward a 50-factory, 500,000-sensor fleet. It includes a separate Terraform root, Kinesis/Firehose ingestion, SSE-KMS lake storage, DynamoDB snapshots, Cognito-backed operational API, Glue ETL, optional SageMaker batch scoring, and optional cross-region recovery. This is a reference design with modeled throughput, not a production deployment.

The original implementation below remains available for comparison. Use a separate Terraform state/workspace for each design.

## Original architecture

```mermaid
flowchart LR
  S[Sensor events] --> K[Kinesis Data Streams]
  K --> L[Lambda processor]
  L --> R[(RDS PostgreSQL)]
  L --> B[(S3 Bronze)]
  B --> G[AWS Glue ETL]
  G --> SI[(S3 Silver)]
  G --> GO[(S3 Gold)]
  GO -. planned Spectrum integration .-> RS[Redshift]
  R -. reference dashboard handler .-> D[Dashboard API]
```

The design assumes 10,000 sensors producing one 100-byte reading every five seconds: 2,000 records/s, approximately 200 KB/s of raw payload before overhead.

## Engineering decisions

- Right-size Kinesis to eight provisioned shards for the assumed workload and headroom; partition-key skew and actual throughput still need benchmarking.
- Retain latest sensor state in PostgreSQL and archive raw batches in S3 with deterministic batch keys.
- Transform raw records into Parquet through Glue, with separate Silver and Gold storage.
- Encrypt storage, restrict Lambda-to-RDS access, and retrieve database credentials from Secrets Manager.
- Configure Redshift pause/resume actions and size the warehouse for the proposed reporting window.

## Validate

```sh
sh build_lambda_package.sh
terraform init -backend=false
terraform validate
terraform fmt -check
python3 -m compileall -q lambda_handler.py dashboard_api.py glue_etl.py
```

The Python syntax check does not verify AWS integration. The Terraform configuration uses AWS provider 5.x and requires review before deployment.

## ETL checks

The Glue job normalizes timestamps to UTC, casts temperatures to numbers and rejects missing sensor IDs, invalid timestamps and non-finite temperatures before writing either output layer. Gold aggregates readings by sensor and one-minute window. Invalid batches stay in Bronze for investigation.

Run the transform tests locally with Python 3.10 and Java 11 (Spark 3.3, matching Glue 4.0):

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The tests don't need an AWS account. They cover timestamp normalization, invalid readings, required fields and per-minute aggregation. Append-mode replay and cross-run window reconciliation are still open issues.

## Scope and limitations

This repository contains an earlier implementation of the architecture refactor, not a deployed or load-tested production system. The dashboard handler is supplied as a reference; its API Gateway resources are not provisioned. The Spectrum SQL requires a separately configured Glue catalog and Redshift role. The Glue job is defined but not scheduled, and bookmark processing is not enabled in this version; incremental processing and duplicate prevention require further work. The default VPC is used for the example.

No savings, latency or throughput targets have been independently measured for this version. Review regional service availability, security, dependencies and estimated AWS charges before any apply.
