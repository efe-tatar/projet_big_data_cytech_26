package fr.cytech.ingestion

import org.apache.spark.sql.SparkSession

/** Spark and RustFS (S3-compatible data lake) settings for exercise 2. */
object SparkConfig {

  val Endpoint  = "http://localhost:9000/"
  val AccessKey = "rustfsadmin"
  val SecretKey = "rustfsadmin"

  /** Bucket holding the raw NYC taxi parquet files written by exercise 1. */
  val RawBucket = "nyc-raw"

  /**
   * Folder where Spark writes its temporary files (shuffle, spills).
   * Kept inside the repo's data/ folder (ignored by git) instead of the system temp folder.
   */
  val LocalDir = "../data/tmp/spark"

  /** Creates a local SparkSession able to read and write s3a:// paths on RustFS. */
  def sparkSession(appName: String): SparkSession = {
    val spark = SparkSession.builder()
      .appName(appName)
      .master("local[*]")
      .config("spark.local.dir", LocalDir)
      .config("spark.hadoop.fs.s3a.access.key", AccessKey)
      .config("spark.hadoop.fs.s3a.secret.key", SecretKey)
      .config("spark.hadoop.fs.s3a.endpoint", Endpoint)
      .config("spark.hadoop.fs.s3a.path.style.access", "true")
      .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
      .config("spark.hadoop.fs.s3a.attempts.maximum", "1")
      .config("spark.hadoop.fs.s3a.connection.establish.timeout", "6000")
      .config("spark.hadoop.fs.s3a.connection.timeout", "5000")
      // buffer uploads in memory instead of local temp files (avoids the Hadoop local FS on Windows)
      .config("spark.hadoop.fs.s3a.fast.upload.buffer", "bytebuffer")
      .getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    spark
  }
}
