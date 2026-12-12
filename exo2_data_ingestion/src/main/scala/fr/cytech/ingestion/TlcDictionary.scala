package fr.cytech.ingestion

/**
 * Allowed codes of the TLC "Data Dictionary - Yellow Taxi Trip Records".
 *
 * They must stay in sync with the reference data of the warehouse
 * (exo3_sql_olap/insertion.sql): a code missing there would make the PostgreSQL insert fail
 * on the foreign key.
 */
object TlcDictionary {

  /** VendorID: 1 Creative Mobile Technologies, 2 Curb Mobility, 6 Myle Technologies, 7 Helix. */
  val VendorIds: Set[Int] = Set(1, 2, 6, 7)

  /** RatecodeID: 1 standard, 2 JFK, 3 Newark, 4 Nassau or Westchester, 5 negotiated, 6 group ride, 99 unknown. */
  val RateCodeIds: Set[Int] = Set(1, 2, 3, 4, 5, 6, 99)

  /** payment_type: 0 Flex Fare, 1 credit card, 2 cash, 3 no charge, 4 dispute, 5 unknown, 6 voided trip. */
  val PaymentTypeIds: Set[Int] = (0 to 6).toSet

  /** PULocationID / DOLocationID: taxi zones of taxi_zone_lookup.csv (264 and 265 are unknown zones). */
  val MinLocationId: Int = 1
  val MaxLocationId: Int = 265

  /** store_and_fwd_flag: Y = stored in the vehicle before being sent, N = sent directly. */
  val StoreAndFwdFlags: Set[String] = Set("Y", "N")
}
