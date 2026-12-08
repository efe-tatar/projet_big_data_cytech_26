package fr.cytech.retrieval

import java.nio.file.{Files, Paths}

/**
 * Entry point of exercise 1.
 *
 * Usage:
 *   sbt "run download <year> <month>"   step 1: downloads the parquet file into ../data/raw
 *   sbt "run upload <year> <month>"     step 2: uploads ../data/raw/<file> to the RustFS bucket nyc-raw
 *   sbt "run ingest <year> <month>"     step 3: streams the file from the TLC website straight into
 *                                       the RustFS bucket nyc-raw, without writing it to disk
 *
 * In the bucket, each file is stored under yellow/year=YYYY/month=MM/ (see S3Config.rawObjectKey).
 */
object Main {

  val RawDir = Paths.get("../data/raw")

  def main(args: Array[String]): Unit = args.toList match {
    case "download" :: year :: month :: Nil => download(year.toInt, month.toInt)
    case "upload" :: year :: month :: Nil   => upload(year.toInt, month.toInt)
    case "ingest" :: year :: month :: Nil   => ingest(year.toInt, month.toInt)
    case _ =>
      System.err.println(
        """Usage:
          |  sbt "run download <year> <month>"
          |  sbt "run upload <year> <month>"
          |  sbt "run ingest <year> <month>"""".stripMargin)
      sys.exit(1)
  }

  private def download(year: Int, month: Int): Unit = {
    println(s"Downloading ${Downloader.url(year, month)} ...")
    val path = Downloader.download(year, month, RawDir)
    println(s"Downloaded: ${path.toAbsolutePath.normalize()} (${Files.size(path) / (1024 * 1024)} MB)")
  }

  private def upload(year: Int, month: Int): Unit = {
    val localFile = RawDir.resolve(Downloader.fileName(year, month))
    val spark = S3Config.sparkSession("exo1-upload")
    try {
      println(s"Uploading ${localFile.toAbsolutePath.normalize()} to bucket ${S3Config.RawBucket} ...")
      val destination = Uploader.uploadFile(
        spark, localFile, S3Config.RawBucket, S3Config.rawObjectKey(year, month))
      println(s"Uploaded: $destination")
      println(s"Check: ${Uploader.countRows(spark, destination)} rows read back from RustFS")
    } finally spark.stop()
  }

  private def ingest(year: Int, month: Int): Unit = {
    val spark = S3Config.sparkSession("exo1-ingest")
    try {
      println(s"Streaming ${Downloader.url(year, month)} to bucket ${S3Config.RawBucket} ...")
      val destination = Uploader.uploadStream(
        spark, Downloader.openStream(year, month), S3Config.RawBucket, S3Config.rawObjectKey(year, month))
      println(s"Ingested: $destination")
      println(s"Check: ${Uploader.countRows(spark, destination)} rows read back from RustFS")
    } finally spark.stop()
  }
}
