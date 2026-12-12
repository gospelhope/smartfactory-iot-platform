"""Called by manually configured EventBridge schedules; jobs are asynchronous."""
import datetime as dt
import os
import boto3


def validate_partition(value, pattern):
    if not isinstance(value, str):
        raise ValueError('partition must be a string')
    parsed = dt.datetime.strptime(value, pattern)
    if parsed.strftime(pattern) != value:
        raise ValueError('partition must use canonical UTC date format')
    return value


def handler(event, context):
    now = dt.datetime.now(dt.timezone.utc)
    action = event['action']
    bucket = os.environ['BUCKET']
    if action == 'hourly_etl':
        hour = (now - dt.timedelta(hours=1)).strftime('%Y/%m/%d/%H')
        window = validate_partition(event.get('window', hour), '%Y/%m/%d/%H')
        return boto3.client('glue').start_job_run(JobName=os.environ['GLUE_JOB'], Arguments={'--mode': 'hourly', '--window': window})['JobRunId']
    day = event.get('day', (now - dt.timedelta(days=1)).strftime('%Y/%m/%d'))
    if action in ('daily_features', 'daily_inference'):
        day = validate_partition(day, '%Y/%m/%d')
    if action == 'daily_features':
        return boto3.client('glue').start_job_run(JobName=os.environ['GLUE_JOB'], Arguments={'--mode': 'daily', '--window': day})['JobRunId']
    if action == 'daily_inference':
        if not os.environ['MODEL']:
            raise ValueError('No validated model configured')
        prefix = f'ml/features/{day}/'
        # Spark completion marker must exist; input manifest excludes _SUCCESS.
        s3 = boto3.client('s3')
        s3.head_object(Bucket=bucket, Key=prefix+'_SUCCESS')
        sm = boto3.client('sagemaker')
        job = f"{os.environ['NAME']}-{day.replace('/', '')}"
        return sm.create_transform_job(TransformJobName=job, ModelName=os.environ['MODEL'],
            BatchStrategy='SingleRecord',
            TransformInput={'DataSource': {'S3DataSource': {'S3DataType': 'S3Prefix', 'S3Uri': f's3://{bucket}/{prefix}part-'}}, 'ContentType': 'application/jsonlines', 'SplitType': 'Line'},
            TransformOutput={'S3OutputPath': f's3://{bucket}/ml/predictions/{day}/', 'Accept': 'application/jsonlines', 'AssembleWith': 'Line', 'KmsKeyId': os.environ['KMS_KEY']},
            TransformResources={'InstanceType': 'ml.m5.large', 'InstanceCount': 1},
            DataProcessing={'InputFilter': '$', 'JoinSource': 'None'})['TransformJobArn']
    if action == 'export':
        return boto3.client('dynamodb').export_table_to_point_in_time(TableArn=os.environ['TABLE_ARN'], S3Bucket=bucket, S3Prefix='dr/exports', S3SseAlgorithm='KMS', S3SseKmsKeyId=os.environ['KMS_KEY'], ExportFormat='DYNAMODB_JSON')['ExportDescription']['ExportArn']
    raise ValueError('unknown action')
