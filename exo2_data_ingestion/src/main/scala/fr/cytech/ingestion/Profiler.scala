package fr.cytech.ingestion

import org.apache.spark.sql.{Column, DataFrame, SparkSession}
import org.apache.spark.sql.functions._

/**
 * Data quality profile of one month of raw yellow taxi trips.
 *
 * Read-only: it prints counts and percentages to the console and writes nothing.
 * Its output is used to decide the cleaning rules of exercise 2 (which rows to reject,
 * which values to fix) and gives the data quality figures of the report.
 */
object Profiler {

  // Thresholds above which a value is reported as suspicious. They are only used for
  // reporting here; the cleaning rules are decided from the results.
  val MaxDistanceMiles: Double = 100.0
  val MaxFareAmount: Double = 500.0
  val MaxDurationMinutes: Double = 24 * 60
  val MaxPassengers: Int = 6

  /** Amount columns that make up total_amount. Some are missing in some years (e.g. cbd_congestion_fee before 2025). */
  private val AmountComponents = Seq(
    "fare_amount", "extra", "mta_tax", "tip_amount", "tolls_amount", "improvement_surcharge",
    "congestion_surcharge", "airport_fee", "cbd_congestion_fee")

  /**
   * Prints the profile of the trips stored at `path`, expected to belong to `fileYear`-`fileMonth`.
   *
   * @param path      parquet file or folder (local path or s3a:// path)
   * @param fileYear  year of the file, used to detect pickups outside the file's month
   * @param fileMonth month of the file (1 to 12)
   */
  def run(spark: SparkSession, path: String, fileYear: Int, fileMonth: Int): Unit = {
    val period = f"$fileYear-$fileMonth%02d"
    println(s"Profiling $path (expected month: $period) ...")
    val raw = spark.read.parquet(path)
    val trips = withDerivedColumns(raw)
    val total = trips.count()
    val outsideMonth = year(col("tpep_pickup_datetime")) =!= fileYear || month(col("tpep_pickup_datetime")) =!= fileMonth

    section(s"Rows: $total")
    printNulls(raw, total)
    printChecks("Dates and durations", dateChecks(period, outsideMonth), trips, total)
    printChecks("Codes outside the TLC data dictionary", codeChecks, trips, total)
    printChecks("Suspicious values", valueChecks, trips, total)
    printChecks("total_amount vs sum of its components", amountChecks, trips, total)
    printPerVendor(trips)
    printPerPaymentType(trips)
    printReversals(trips, total)
    printDistributions(trips)
    printQuantiles(trips)
    printPickupsOutsideMonth(trips, period, outsideMonth)
  }

  // ---------------------------------------------------------------------------
  // Derived columns
  // ---------------------------------------------------------------------------

  /**
   * Adds the columns used by several checks:
   *  - duration_minutes: dropoff - pickup, in minutes (negative if dropoff is before pickup)
   *  - total_minus_components: total_amount - sum of the amount components (NULL counted as 0)
   *  - has_negative_component: true if at least one amount component is negative
   */
  private def withDerivedColumns(raw: DataFrame): DataFrame = {
    val components = AmountComponents.map(name => optionalColumn(raw, name))
    val componentsSum = components.map(c => coalesce(c, lit(0.0))).reduce(_ + _)
    val hasNegative = components.map(c => coalesce(c < 0, lit(false))).reduce(_ || _)
    raw
      .withColumn("duration_minutes",
        expr("timestampdiff(SECOND, tpep_pickup_datetime, tpep_dropoff_datetime)") / 60.0)
      .withColumn("total_minus_components", round(col("total_amount") - componentsSum, 2))
      .withColumn("has_negative_component", hasNegative)
  }

  /** The column if the file has it (names are case-insensitive, e.g. Airport_fee), NULL otherwise. */
  private def optionalColumn(df: DataFrame, name: String): Column =
    if (df.columns.exists(_.equalsIgnoreCase(name))) col(name) else lit(null).cast("double")

  // ---------------------------------------------------------------------------
  // Checks: each one is a label and a condition, counted over all rows
  // ---------------------------------------------------------------------------

  private def dateChecks(period: String, outsideMonth: Column): Seq[(String, Column)] = {
    val duration = col("duration_minutes")
    Seq(
      s"pickup outside $period" -> outsideMonth,
      "dropoff before pickup" -> (duration < 0),
      "duration = 0" -> (duration === 0),
      s"duration > ${MaxDurationMinutes.toInt} min" -> (duration > MaxDurationMinutes)
    )
  }

  private def codeChecks: Seq[(String, Column)] = {
    def notIn(name: String, allowed: Set[Int]): Column =
      col(name).isNotNull && !col(name).isin(allowed.toSeq: _*)
    def outsideZones(name: String): Column =
      col(name).isNotNull && !col(name).between(TlcDictionary.MinLocationId, TlcDictionary.MaxLocationId)
    Seq(
      "VendorID not in dictionary" -> notIn("VendorID", TlcDictionary.VendorIds),
      "RatecodeID not in dictionary" -> notIn("RatecodeID", TlcDictionary.RateCodeIds),
      "payment_type not in dictionary" -> notIn("payment_type", TlcDictionary.PaymentTypeIds),
      "PULocationID outside 1-265" -> outsideZones("PULocationID"),
      "DOLocationID outside 1-265" -> outsideZones("DOLocationID"),
      "store_and_fwd_flag not Y/N" ->
        (col("store_and_fwd_flag").isNotNull && !col("store_and_fwd_flag").isin(TlcDictionary.StoreAndFwdFlags.toSeq: _*))
    )
  }

  private def valueChecks: Seq[(String, Column)] = Seq(
    "passenger_count = 0" -> (col("passenger_count") === 0),
    s"passenger_count > $MaxPassengers" -> (col("passenger_count") > MaxPassengers),
    "trip_distance < 0" -> (col("trip_distance") < 0),
    "trip_distance = 0" -> (col("trip_distance") === 0),
    s"trip_distance > $MaxDistanceMiles miles" -> (col("trip_distance") > MaxDistanceMiles),
    "fare_amount < 0" -> (col("fare_amount") < 0),
    "fare_amount = 0" -> (col("fare_amount") === 0),
    s"fare_amount > $MaxFareAmount" -> (col("fare_amount") > MaxFareAmount),
    "total_amount < 0" -> (col("total_amount") < 0),
    "tip_amount < 0" -> (col("tip_amount") < 0),
    "at least one amount component < 0" -> col("has_negative_component")
  )

  private def amountChecks: Seq[(String, Column)] = {
    val diff = col("total_minus_components")
    Seq(
      "total_amount = sum of components" -> (abs(diff) <= 0.01),
      "total_amount != sum of components" -> (abs(diff) > 0.01),
      "  of which difference = -congestion_surcharge" -> (abs(diff) > 0.01 && differenceIsCongestion)
    )
  }

  /** True when total_amount equals the sum of the components minus congestion_surcharge (counted twice). */
  private def differenceIsCongestion: Column =
    abs(col("total_minus_components") + coalesce(col("congestion_surcharge"), lit(0.0))) <= 0.01

  /** Counts every condition in a single pass over the data, then prints count and percentage. */
  private def printChecks(title: String, checks: Seq[(String, Column)], trips: DataFrame, total: Long): Unit = {
    section(title)
    val counters = checks.map { case (label, condition) => sum(when(condition, 1L).otherwise(0L)).as(label) }
    val counts = trips.agg(counters.head, counters.tail: _*).head()
    checks.zipWithIndex.foreach { case ((label, _), i) =>
      printLine(label, if (counts.isNullAt(i)) 0L else counts.getLong(i), total)
    }
  }

  // ---------------------------------------------------------------------------
  // Other sections
  // ---------------------------------------------------------------------------

  /** NULL count of every raw column. */
  private def printNulls(raw: DataFrame, total: Long): Unit = {
    section("NULL values per column")
    val counters = raw.columns.toSeq.map(name => count(when(col(name).isNull, 1)).as(name))
    val counts = raw.agg(counters.head, counters.tail: _*).head()
    raw.columns.zipWithIndex.foreach { case (name, i) => printLine(name, counts.getLong(i), total) }
  }

  /** Per vendor: share of passenger_count = 0 or NULL, and total_amount consistency. */
  private def printPerVendor(trips: DataFrame): Unit = {
    section("Per vendor (percentages of the vendor's trips)")
    val mismatch = abs(col("total_minus_components")) > 0.01
    trips.groupBy("VendorID")
      .agg(
        count(lit(1)).as("rows"),
        percentOf(col("passenger_count") === 0).as("% passengers = 0"),
        percentOf(col("passenger_count").isNull).as("% passengers null"),
        percentOf(mismatch).as("% total != components"),
        percentOf(mismatch && differenceIsCongestion).as("% diff = -congestion"))
      .orderBy("VendorID")
      .show(truncate = false)
  }

  /** Per payment type: missing values (Flex Fare), negative amounts (refunds, disputes) and zero distances. */
  private def printPerPaymentType(trips: DataFrame): Unit = {
    section("Per payment type (percentages of the payment type's trips)")
    trips.groupBy("payment_type")
      .agg(
        count(lit(1)).as("rows"),
        percentOf(col("RatecodeID").isNull).as("% RatecodeID null"),
        percentOf(col("passenger_count").isNull).as("% passengers null"),
        percentOf(col("fare_amount") < 0).as("% fare < 0"),
        percentOf(col("total_amount") < 0).as("% total < 0"),
        percentOf(col("trip_distance") === 0).as("% distance = 0"))
      .orderBy("payment_type")
      .show(truncate = false)
  }

  /**
   * Checks whether a negative total_amount is the reversal of another row: a positive "twin" with
   * the same vendor, pickup and dropoff times and zones. If most negative rows have one, a refund
   * is stored as a second row, and counting every row as a trip counts refunded trips twice.
   */
  private def printReversals(trips: DataFrame, total: Long): Unit = {
    section("Negative total_amount: reversal of another row?")
    val tripKey = Seq("VendorID", "tpep_pickup_datetime", "tpep_dropoff_datetime", "PULocationID", "DOLocationID")
    val negatives = trips.filter(col("total_amount") < 0)
      .select(tripKey.map(col) :+ (-col("total_amount")).as("amount"): _*)
    val positives = trips.filter(col("total_amount") > 0)
      .select(tripKey.map(col) :+ col("total_amount").as("amount"): _*)

    val negativeCount = negatives.count()
    val sameTrip = negatives.join(positives.select(tripKey.map(col): _*).distinct(), tripKey, "left_semi").count()
    val sameTripAndAmount = negatives.join(positives.distinct(), tripKey :+ "amount", "left_semi").count()

    printLine("rows with total_amount < 0", negativeCount, total)
    printLine("  with a positive row for the same trip", sameTrip, total)
    printLine("  with a positive row for the same trip and amount", sameTripAndAmount, total)
    printLine("  without any positive row for the same trip", negativeCount - sameTrip, total)
  }

  /** Percentage of the rows of a group that meet `condition`, rounded to 2 decimals. */
  private def percentOf(condition: Column): Column = round(avg(when(condition, 1.0).otherwise(0.0)) * 100, 2)

  /** Number of trips per value of the code columns. */
  private def printDistributions(trips: DataFrame): Unit =
    Seq("VendorID", "RatecodeID", "payment_type", "passenger_count", "store_and_fwd_flag").foreach { name =>
      section(s"Distribution of $name")
      trips.groupBy(name).count().orderBy(name).show(30, truncate = false)
    }

  /** Min, 1st percentile, median, 99th percentile and max of the main measures. */
  private def printQuantiles(trips: DataFrame): Unit = {
    section("Quantiles (approximate)")
    val measures = Seq("trip_distance", "duration_minutes", "fare_amount", "tip_amount", "total_amount")
    val perMeasure = measures.map { name =>
      trips.agg(
        min(name).cast("double").as("min"),
        expr(s"percentile_approx($name, array(0.01, 0.5, 0.99))").as("p"),
        max(name).cast("double").as("max"))
        .select(lit(name).as("measure"), col("min"), col("p")(0).as("p1"), col("p")(1).as("median"),
          col("p")(2).as("p99"), col("max"))
    }
    perMeasure.reduce(_ union _).show(truncate = false)
  }

  /** Pickup dates found outside the file's month, most frequent first. */
  private def printPickupsOutsideMonth(trips: DataFrame, period: String, outsideMonth: Column): Unit = {
    section(s"Pickup dates outside $period (top 20)")
    trips.filter(outsideMonth)
      .groupBy(to_date(col("tpep_pickup_datetime")).as("pickup_date"))
      .count()
      .orderBy(desc("count"))
      .show(20, truncate = false)
  }

  // ---------------------------------------------------------------------------
  // Output helpers
  // ---------------------------------------------------------------------------

  private def section(title: String): Unit = println(s"\n=== $title")

  private def printLine(label: String, count: Long, total: Long): Unit = {
    val percent = if (total == 0) 0.0 else count * 100.0 / total
    println(f"  $label%-50s $count%12d  $percent%8.3f %%")
  }
}
