package fr.cytech.ingestion

import scala.util.Try

/**
 * Entry point of exercise 2.
 *
 * Usage:
 *   sbt "run explore"                       reads s3a://nyc-raw/yellow/ and prints schema, row count and a sample
 *   sbt "run explore <path>"                same, on another path (a folder or a single parquet file)
 *   sbt "run profile <year> <month>"        data quality profile of one month stored in RustFS
 *   sbt "run profile <year> <month> <path>" same, on another path (e.g. a local file of data/raw)
 */
object Main {

  val DefaultRawPath = s"s3a://${SparkConfig.RawBucket}/yellow/"

  /** Folder of one month in the data lake, as written by exercise 1. */
  def monthRawPath(year: Int, month: Int): String =
    f"s3a://${SparkConfig.RawBucket}/yellow/year=$year/month=$month%02d/"

  def main(args: Array[String]): Unit = args.toList match {
    case "explore" :: Nil                   => explore(DefaultRawPath)
    case "explore" :: path :: Nil           => explore(path)
    case "profile" :: y :: m :: Nil         => profile(y, m, None)
    case "profile" :: y :: m :: path :: Nil => profile(y, m, Some(path))
    case _                                  => usage()
  }

  private def usage(): Nothing = {
    System.err.println(
      """Usage:
        |  sbt "run explore"
        |  sbt "run explore <path>"
        |  sbt "run profile <year> <month>"
        |  sbt "run profile <year> <month> <path>"""".stripMargin)
    sys.exit(1)
  }

  /** Parses "<year> <month>" (month between 1 and 12), None if invalid. */
  private def parseYearMonth(y: String, m: String): Option[(Int, Int)] =
    for {
      year  <- Try(y.toInt).toOption
      month <- Try(m.toInt).toOption if month >= 1 && month <= 12
    } yield (year, month)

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

  /** Data quality profile of one month (RustFS by default, or `path`), see [[Profiler]]. */
  private def profile(y: String, m: String, path: Option[String]): Unit = {
    val (year, month) = parseYearMonth(y, m).getOrElse(usage())
    val spark = SparkConfig.sparkSession("exo2-profile")
    try Profiler.run(spark, path.getOrElse(monthRawPath(year, month)), year, month)
    finally spark.stop()
  }
}
