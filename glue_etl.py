"""Transform Bronze sensor readings into Silver and Gold Parquet."""
import sys

from pyspark.sql import functions as F


def to_silver(raw):
    required = {"sensor_id", "timestamp", "temperature"}
    missing = required.difference(raw.columns)
    if missing:
        raise ValueError("missing sensor fields: " + ", ".join(sorted(missing)))

    return (
        raw.withColumn("sensor_id", F.trim(F.col("sensor_id").cast("string")))
        .withColumn("event_timestamp", F.to_timestamp("timestamp"))
        .withColumn("temperature", F.col("temperature").cast("double"))
        .withColumn("event_date", F.to_date("event_timestamp"))
    )


def invalid_readings(silver):
    return silver.filter(
        F.col("sensor_id").isNull()
        | (F.col("sensor_id") == "")
        | F.col("event_timestamp").isNull()
        | F.col("temperature").isNull()
        | F.isnan("temperature")
        | (F.abs(F.col("temperature")) == float("inf"))
    )


def to_gold(silver):
    return (
        silver.groupBy("sensor_id", F.window("event_timestamp", "1 minute"))
        .agg(
            F.count("*").alias("reading_count"),
            F.avg("temperature").alias("average_temperature"),
        )
    )


def main():
    from awsglue.context import GlueContext
    from awsglue.job import Job
    from awsglue.utils import getResolvedOptions
    from pyspark.context import SparkContext

    args = getResolvedOptions(
        sys.argv, ["JOB_NAME", "source_bucket", "target_bucket", "analytics_bucket"]
    )
    glue_context = GlueContext(SparkContext.getOrCreate())
    spark = glue_context.spark_session
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    # Invalid casts become null, so the quality check can catch them.
    spark.conf.set("spark.sql.ansi.enabled", "false")
    job = Job(glue_context)
    job.init(args["JOB_NAME"], args)

    raw = glue_context.create_dynamic_frame.from_options(
        connection_type="s3",
        connection_options={
            "paths": [f"s3://{args['source_bucket']}/events/"],
            "recurse": True,
        },
        format="json",
        transformation_ctx="bronze_events",
    )

    if raw.count() > 0:
        silver = to_silver(raw.toDF()).cache()
        try:
            # Fail before writing either layer; raw data stays in Bronze.
            if invalid_readings(silver).limit(1).count():
                raise ValueError("invalid sensor readings found in Bronze")

            silver.write.mode("append").partitionBy("event_date").parquet(
                f"s3://{args['target_bucket']}/silver/"
            )
            to_gold(silver).write.mode("append").parquet(
                f"s3://{args['analytics_bucket']}/gold/"
            )
        finally:
            silver.unpersist()

    job.commit()


if __name__ == "__main__":
    main()
