package fr.cytech.retrieval

import java.io.InputStream
import java.nio.file.{Files, Path => JPath}

import org.apache.hadoop.fs.{FileSystem, Path}
import org.apache.hadoop.io.IOUtils
import org.apache.spark.sql.SparkSession

/** Uploads parquet files to the RustFS data lake. */
object Uploader {

  /**
   * Writes the content of a stream to s3a://<bucket>/<objectName>, unchanged, and returns the destination path.
   *
   * The bytes are copied as-is (one object) instead of going through spark.read/write, which would
   * rewrite the parquet file as a folder of part-files. The stream is closed at the end.
   */
  def uploadStream(spark: SparkSession, in: InputStream, bucket: String, objectName: String): Path = {
    val destination = new Path(s"s3a://$bucket/$objectName")
    val fs = FileSystem.get(destination.toUri, spark.sparkContext.hadoopConfiguration)
    val out = fs.create(destination, true)
    // copyBytes closes both streams when the last argument is true
    IOUtils.copyBytes(in, out, 1024 * 1024, true)
    destination
  }

  /**
   * Copies a local file to s3a://<bucket>/<objectName> and returns the destination path.
   *
   * The local file is read with java.nio rather than the Hadoop local FileSystem, which would
   * require winutils.exe on Windows.
   */
  def uploadFile(spark: SparkSession, localFile: JPath, bucket: String, objectName: String): Path = {
    require(Files.exists(localFile), s"local file not found: ${localFile.toAbsolutePath.normalize()}")
    uploadStream(spark, Files.newInputStream(localFile), bucket, objectName)
  }

  /** Reads back an uploaded parquet file with Spark and returns its number of rows. */
  def countRows(spark: SparkSession, path: Path): Long =
    spark.read.parquet(path.toString).count()
}
