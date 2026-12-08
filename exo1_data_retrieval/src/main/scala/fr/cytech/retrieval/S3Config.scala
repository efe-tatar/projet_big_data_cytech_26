package fr.cytech.retrieval

import org.apache.spark.sql.SparkSession

/** Connection settings for the RustFS data lake (S3-compatible). */
object S3Config {

  val Endpoint  = "http://localhost:9000/"
  val AccessKey = "rustfsadmin"
  val SecretKey = "rustfsadmin"

  /** Bucket that stores the raw NYC taxi parquet files. */
  val RawBucket = "nyc-raw"

  /**
   * Object key of a month's raw file inside the bucket,
   * e.g. yellow/year=2024/month=01/yellow_tripdata_2024-01.parquet
   *
   * The year=/month= folder names let Spark add year and month columns when reading
   * the whole yellow/ folder, and read only the months it needs (partition discovery).
   */
  def rawObjectKey(year: Int, month: Int): String =
    f"yellow/year=$year%04d/month=$month%02d/${Downloader.fileName(year, month)}"

  /**
   * Creates a local SparkSession able to read and write s3a:// paths on RustFS.
   *
   * The keys use the "spark.hadoop." prefix so that Spark also copies them into the Hadoop
   * configuration, which is needed by the Hadoop FileSystem API (not only by spark.read/write).
   */
  def sparkSession(appName: String): SparkSession = {
    val spark = SparkSession.builder()
      .appName(appName)
      .master("local[*]")
      .config("spark.hadoop.fs.s3a.access.key", AccessKey)
      .config("spark.hadoop.fs.s3a.secret.key", SecretKey)
      .config("spark.hadoop.fs.s3a.endpoint", Endpoint)
      .config("spark.hadoop.fs.s3a.path.style.access", "true")
      .config("spark.hadoop.fs.s3a.connection.ssl.enable", "false")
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
