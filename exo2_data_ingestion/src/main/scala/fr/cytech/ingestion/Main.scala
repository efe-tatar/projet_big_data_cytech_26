package fr.cytech.ingestion

/**
 * Entry point of exercise 2.
 *
 * Usage:
 *   sbt "run explore"          reads s3a://nyc-raw/yellow/ and prints schema, row count and a sample
 *   sbt "run explore <path>"   same, on another path (a folder or a single parquet file)
 */
object Main {

  val DefaultRawPath = s"s3a://${SparkConfig.RawBucket}/yellow/"

  def main(args: Array[String]): Unit = args.toList match {
    case "explore" :: Nil         => explore(DefaultRawPath)
    case "explore" :: path :: Nil => explore(path)
    case _ =>
      System.err.println(
        """Usage:
          |  sbt "run explore"
          |  sbt "run explore <path>"""".stripMargin)
      sys.exit(1)
  }

  /** Smoke test: checks that the raw data in RustFS can be read with Spark. */
  private def explore(path: String): Unit = {
    val spark = SparkConfig.sparkSession("exo2-explore")
    try {
      println(s"Reading $path ...")
      val raw = spark.read.parquet(path)
      raw.printSchema()
      println(s"Rows: ${raw.count()}")
      raw.show(5, truncate = false)
    } finally spark.stop()
  }
}
