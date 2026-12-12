# SmartFactory | fleet-scale infrastructure

Event-driven industrial telemetry, real-time machine state, historical analytics and batch risk scoring.

The design covers 50 factories, 100,000 machines, 500,000 sensors and 1B readings/day. This Terraform root defines a smaller test profile and a production profile for the same architecture. It is not a record of a production deployment.

## Layout

| File | Purpose |
|---|---|
| `providers.tf`, `variables.tf`, `outputs.tf` | Provider versions, inputs, useful endpoints |
| `networking.tf` | Two AZs, public/reserved and private subnets, ML security group, S3 gateway endpoint |
| `ingestion.tf` | Encrypted Kinesis stream and buffered Firehose delivery |
| `storage.tf`, `recovery.tf` | Versioned SSE-KMS lake, lifecycle, DynamoDB PITR, optional cross-region S3 replication |
| `compute.tf`, `api.tf` | Stream processor, operational API, scheduler, risk updates and Cognito JWT authentication |
| `analytics.tf`, `glue/etl.py` | Glue job and catalog database; Bronze to Silver to Gold, daily features |
| `ml.tf` | Optional SageMaker model with private VPC configuration |
| `security.tf`, `monitoring.tf` | Service roles, policies, metrics and alarms |
| `lambda/`, `tests/` | Application handlers and local unit tests |

## Scope / coverage

13 of 20 diagram services have unconditional Terraform resource definitions: Kinesis Data Streams, Data Firehose, Lambda, S3, DynamoDB, Glue, API Gateway, Cognito, SNS, VPC, IAM, KMS, CloudWatch. SageMaker AI has a conditional model definition and execution role (14th service, 70% design coverage; 65% without a configured model). Coverage counts distinct diagram services, not each resource or repeated icon. S3 replication is conditional on the recovery flag. Glue Catalog database is defined; query tables are a manual setup step. No cloud deployment is claimed.

The remaining six services: IoT Greengrass, IoT Core, EventBridge, Athena, QuickSight and CloudTrail are manual/production integration steps, not Terraform-provisioned. The ML training job, trained artifact, dashboard UI and physical gateway software are not included. The five-minute snapshots, RTO/RPO and latency targets remain design targets.

## Before running

- Terraform >=1.9, AWS CLI v2, Python 3.12 (for tests), AWS credentials from an authorized lab or sandbox. AWS provider pinned to 5.99.x. Run this Terraform root separately from the earlier implementation.
- Sandbox permissions may prevent IAM role creation, KMS, Firehose, Glue, Cognito, SageMaker or replication. `terraform validate` is local schema validation after provider install; it does not prove permission or deployment. Never use a personal paid account without budget controls and approval.
- The default lab profile is one shard, no replication and no SageMaker model. No job starts automatically. Even the lab profile can incur charges. The production profile (16 shards, DR enabled) is for design review, not a small-budget apply.
- State is local for this reference implementation. For a team/production deployment, use a separately bootstrapped encrypted, versioned S3 backend with Terraform state locking; keep state out of Git. No secrets are declared in these files.

```sh
terraform init
terraform fmt -recursive
terraform validate
terraform fmt -check -recursive
```

If credentials are available, `aws sts get-caller-identity` and `terraform plan -out=lab.tfplan` can check the lab profile. Review the plan; do not apply automatically. `terraform plan -var-file=production.tfvars.example` is optional and needs valid credentials. Do not commit `.terraform`, state, plan, credentials or provider binaries. Keep the generated `.terraform.lock.hcl` for reproducibility.

## Data contract / smoke test

Each JSON record has a `readings` list of 1–10 readings. The gateway groups readings by machine (partition key machine_id), flushes at 10 or 1 second and marks one snapshot candidate per machine per five-minute window using `snapshot: true`. Snapshot flag generation is part of the edge component not implemented in this reference. Every reading is checked against the example temperature threshold (85 °C; tune per machine). The gateway must assign globally unique machine/sensor IDs and epoch seconds; units are agreed at the edge. Real industrial equipment should use its own safety thresholds and PLC controls. Send only synthetic data in the lab.

Example after a successful lab deployment:

```sh
python3 - <<'PY'
import json,time
r={'machine_id':'m-01','sensor_id':'s-01','ts':int(time.time()),'temperature':72.5,'vibration':0.6,'pressure':2.0,'snapshot':True}
open('/tmp/sf-reading.json','w').write(json.dumps({'readings':[r]}))
PY
aws kinesis put-record --stream-name "$(terraform output -raw stream_name)" --partition-key m-01 --data fileb:///tmp/sf-reading.json
aws dynamodb get-item --table-name "$(terraform output -raw machine_table)" --key '{"machine_id":{"S":"m-01"}}'
aws s3 ls "s3://$(terraform output -raw lake_bucket)/bronze/" --recursive
```

Allow Firehose buffer delivery and Lambda processing before checking. Check CloudWatch logs and iterator age; send a synthetic temperature above 85 to exercise SNS after confirming the email subscription. A repeat can produce duplicate emails (standard SNS + at-least-once stream processing). For production, implement durable anomaly coalescing/outbox, per-machine thresholds and incident deduplication before enabling email at scale. The current state table holds one item per machine; it is not an anomaly history database. All raw data, including malformed messages, travels independently to Bronze. Invalid records are logged and skipped by stream processing; exhausted/expired records need replay from the archive. Conditional writes prevent stale snapshot windows from replacing newer data.

Malformed envelopes, boolean timestamps/measurements, blank IDs, non-finite values and non-boolean snapshot flags are rejected. Retryable processing errors report the first failed sequence number; subsequent records are replayed by the event source. Scheduler overrides must be canonical UTC partitions (`YYYY/MM/DD/HH` for hourly ETL, `YYYY/MM/DD` for daily jobs); invalid dates are rejected before AWS API calls. Repeated daily inference job submission and durable alert deduplication remain production hardening tasks.

Run local tests (mocked AWS clients, no credentials):

```sh
python3 -m pip install -r requirements-dev.txt
python3 -m unittest discover -s tests -v
```

## Manual integration steps (diagram scope)

1. **Greengrass / IoT Core:** provision per-gateway X.509 identity and least-privilege topic policy. Configure a Greengrass component to batch/mark snapshots, persist an encrypted 24h local spool and reconnect with backoff. Publish to `smartfactory/telemetry/<machine_id>`. Configure an IoT SQL rule `SELECT * FROM 'smartfactory/telemetry/+'` with Kinesis action, partition key `${topic(3)}`, service role trusted by `iot.amazonaws.com`, scoped `kinesis:PutRecord` and KMS `GenerateDataKey` permissions. Include an error action/monitoring. A gateway serving many machines must flush each machine separately; the assumed 10-reading average needs measurement and may require aggregating by gateway instead (then partition ordering changes).
2. **EventBridge:** schedule Lambda `scheduler_function` with payloads `{"action":"hourly_etl"}` at minute 10 every hour (previous UTC hour), `{"action":"daily_features"}` at 01:00 UTC, `{"action":"daily_inference"}` at 02:00 UTC, and `{"action":"export"}` hourly if DR is enabled. Grant only the schedule execution role invoke permission; configure failure alerts and retries. A time gap is not a guarantee of completion: production should gate daily features on all expected hourly jobs and start inference only after the feature job succeeds. The handler checks `_SUCCESS`, not the completeness of the input day. Firehose partitions by arrival time, not sensor event time; re-run an explicit `window` for late delivery and reconcile duplicate readings across partitions. Use a job-run lock to prevent overlapping rewrites. Export from PITR is asynchronous; monitor export completion and S3 replication age. A 1h RPO is a target, not guaranteed by hourly exports.
3. **Athena / QuickSight:** in the Glue Catalog database create external Parquet tables for `silver/` and `gold/` with date/hour partitions (the ETL writes yyyy/MM/dd/HH paths). Use explicit partition locations or partition projection, not `MSCK REPAIR` on non-Hive directory names. Create an encrypted Athena workgroup/result prefix and QuickSight dataset/role with scoped lake and KMS access. QuickSight is historical BI, not the live monitoring UI. The operational UI calls API Gateway with a Cognito JWT. For demo, create operator users through Cognito admin provisioning and authenticate via SRP. All demo users have fleet-wide read access; production requires facility-level authorization, MFA and audit logging. API stage throttling is a lab value (50 rps); increase only after quota/latency tests.
4. **SageMaker:** train on historical maintenance/failure labels using time-separated validation and a baseline model; prevent leakage, evaluate precision/recall and false negatives. No training labels were supplied. Package a tested inference container and model artifact in `ml/models/`; set `model_image_uri` and `model_artifact_uri`. Use a same-account ECR image or verify the approved image permissions. The batch container must accept a JSON line containing machine_id and numerical features, return a JSON line containing machine_id and risk_score (0–1), and work without internet. The Glue job writes daily features; scheduler starts a one-instance batch transform only after `_SUCCESS`. The risk Lambda reads `.out` files and conditionally updates DynamoDB by scoring date. No model accuracy or inference capacity has been measured; size the batch job on real data. No persistent endpoint is used.
5. **CloudTrail:** create a multi-region trail with encrypted log storage, log-file integrity validation and retention, with access separate from telemetry. API management events alone are not complete data-access auditing; enable selected data events if required and budget their cost.

## Sizing and cost assumptions for documentation

- 250 bytes/reading, 3x peak; 11,574 readings/s average, 34,722 peak; 2.89/8.68 MB/s raw. 250 GB/day, 7.5 TB/30 days (decimal). Envelope overhead and compression measured later.
- 16 provisioned shards and 24h retention; 10 readings/message assumed, ~3,472 peak records/s. Two shared consumers (Firehose and Lambda) each read the stream. Test partition skew, effective payload, message batching and throttling. The 10/1s limits do not guarantee an average of 10, especially with machine-keyed batching. If measured batching is lower, increase shard count (up to 48 in the original unbatched sizing) or aggregate by gateway with revised ordering. No capacity claim is proven.
- A snapshot per machine per 5 minutes = 28.8M successful updates/day at full fleet activity, plus conditional failures, risk updates and API reads. Model DynamoDB requests and costs accordingly, not one write per reading. Threshold SNS notifications depend on anomaly frequency and duplicates; direct per-reading alerts are only a prototype and need rate limiting/coalescing.
- S3 Bronze transitions after 30d and expires at 365d; Silver 90d, Gold 365d. Version retention adds storage. Recovery copies retain up to 365d, including Silver/Gold; measure actual compressed sizes and include replication, KMS and retained versions in the workbook. Scheduled exports use `dr/exports/`; set a shorter rolling export retention if the backup policy permits.
- Private ML subnets have S3 gateway routing and no NAT. Reserved public subnets have an IGW route but no workload. Managed services are outside the customer VPC. S3, KMS, logs and networking actions with wildcard resource requirements are scoped where practical; audit policies further before production.

## Cleanup

Only if you applied to a disposable lab: stop schedules and jobs, remove lab objects and **all** object versions/delete markers from the dedicated buckets, then run `terraform destroy` with the same variables. KMS keys enter scheduled deletion; do not delete resources belonging to other work. No `force_destroy` is enabled. Do not remove local state from an active deployment before cleanup.

## Verification and provenance

Originally developed for Northeastern University's ITC6670 Cloud Data Architecture, Engineering, and Analytics course, with AI assistance in drafting and technical review. The recovered December 4 validation log records successful Terraform format and schema checks. That is historical evidence, not a fresh check of this repository or proof of deployment. The local Python tests use mocked AWS clients and do not verify real AWS integration. Review and validate before planning or applying.

Technical references reviewed December 4, 2026:
- https://registry.terraform.io/providers/hashicorp/aws/5.99.0/docs/resources/kinesis_firehose_delivery_stream
- https://docs.aws.amazon.com/lambda/latest/dg/services-kinesis-parameters.html
- https://docs.aws.amazon.com/lambda/latest/dg/services-kinesis-batchfailurereporting.html
- https://docs.aws.amazon.com/iot/latest/developerguide/kinesis-rule-action.html
- https://docs.aws.amazon.com/sagemaker/latest/dg/batch-vpc.html
- https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/sagemaker_model
