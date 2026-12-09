"""Hourly Bronze -> Silver -> Gold, plus daily batch-inference features."""
import sys
from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.context import SparkContext
from pyspark.sql import functions as F, types as T

args = getResolvedOptions(sys.argv, ['JOB_NAME', 'bucket', 'mode', 'window'])
ctx = GlueContext(SparkContext.getOrCreate())
spark = ctx.spark_session
job = Job(ctx)
job.init(args['JOB_NAME'], args)
root = 's3://' + args['bucket'] + '/'
window = args['window']
schema = T.StructType([T.StructField('readings', T.ArrayType(T.StructType([
    T.StructField('machine_id', T.StringType()), T.StructField('sensor_id', T.StringType()),
    T.StructField('ts', T.LongType()), T.StructField('temperature', T.DoubleType()),
    T.StructField('vibration', T.DoubleType()), T.StructField('pressure', T.DoubleType())])))])
if args['mode'] == 'hourly':
    readings = (spark.read.schema(schema).json(root + 'bronze/' + window + '/')
        .select(F.explode('readings').alias('reading')).select('reading.*')
        .dropna().filter('ts > 0').dropDuplicates(['machine_id','sensor_id','ts']))
    readings.write.mode('overwrite').parquet(root + 'silver/' + window + '/')
    gold = readings.groupBy('machine_id').agg(F.avg('temperature').alias('avg_temp'),
        F.max('temperature').alias('max_temp'), F.avg('vibration').alias('avg_vibration'),
        F.avg('pressure').alias('avg_pressure'), F.count('*').alias('reading_count'))
    gold.write.mode('overwrite').parquet(root + 'gold/' + window + '/')
elif args['mode'] == 'daily':
    gold = spark.read.parquet(root + 'gold/' + window + '/*/')
    # Weighted means prevent small hourly windows from dominating the feature.
    features = gold.groupBy('machine_id').agg(
        (F.sum(F.col('avg_temp')*F.col('reading_count'))/F.sum('reading_count')).alias('avg_temp'),
        F.max('max_temp').alias('max_temp'),
        (F.sum(F.col('avg_vibration')*F.col('reading_count'))/F.sum('reading_count')).alias('avg_vibration'),
        (F.sum(F.col('avg_pressure')*F.col('reading_count'))/F.sum('reading_count')).alias('avg_pressure'))
    features.coalesce(32).write.mode('overwrite').json(root + 'ml/features/' + window + '/')
else:
    raise ValueError('unknown ETL mode')
job.commit()
