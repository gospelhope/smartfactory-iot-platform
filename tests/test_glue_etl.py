import pytest
from pyspark.sql import SparkSession

from glue_etl import invalid_readings, to_gold, to_silver


@pytest.fixture(scope="module")
def spark():
    session = (
        SparkSession.builder.master("local[2]")
        .appName("smartfactory-tests")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.ansi.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .getOrCreate()
    )
    yield session
    session.stop()


def test_silver_normalizes_readings(spark):
    raw = spark.createDataFrame(
        [(" sensor-1 ", "2026-01-01T23:30:00-02:00", "20.5")],
        ["sensor_id", "timestamp", "temperature"],
    )
    silver = to_silver(raw)
    row = silver.first()
    assert row.sensor_id == "sensor-1"
    assert row.temperature == 20.5
    assert str(row.event_date) == "2026-01-02"
    assert invalid_readings(silver).count() == 0


def test_missing_columns(spark):
    raw = spark.createDataFrame([("sensor-1",)], ["sensor_id"])
    with pytest.raises(ValueError, match="temperature, timestamp"):
        to_silver(raw)


def test_invalid_readings(spark):
    raw = spark.createDataFrame(
        [
            ("", "2026-01-01T00:00:00Z", "20"),
            ("s1", "invalid", "20"),
            ("s1", "2026-01-01T00:00:00Z", "bad"),
            ("s1", "2026-01-01T00:00:00Z", "NaN"),
            ("s1", "2026-01-01T00:00:00Z", "Infinity"),
            (None, "2026-01-01T00:00:00Z", "20"),
            ("s2", "2026-01-01T00:00:00Z", "22"),
        ],
        "sensor_id string, timestamp string, temperature string",
    )
    assert invalid_readings(to_silver(raw)).count() == 6


def test_gold_groups_by_sensor_and_minute(spark):
    raw = spark.createDataFrame(
        [
            ("s1", "2026-01-01T00:00:01Z", "20"),
            ("s1", "2026-01-01T00:00:45Z", "24"),
            ("s1", "2026-01-01T00:01:00Z", "30"),
            ("s2", "2026-01-01T00:00:15Z", "40"),
        ],
        ["sensor_id", "timestamp", "temperature"],
    )
    rows = to_gold(to_silver(raw)).orderBy("sensor_id", "window").collect()
    assert [(r.sensor_id, r.reading_count, r.average_temperature) for r in rows] == [
        ("s1", 2, 22.0),
        ("s1", 1, 30.0),
        ("s2", 1, 40.0),
    ]
