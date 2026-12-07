import db, main


def test_feed_records_and_blacklist(tmp_path):
    db.init(str(tmp_path))
    pool = {"id": "solana_P1", "attributes": {"address": "P1", "pool_created_at": None, "reserve_in_usd": "5000",
            "volume_usd": {"m5": "900"}, "transactions": {"m5": {"buys": 10, "sells": 5}},
            "fdv_usd": "100000", "base_token_price_usd": "0.001"},
            "relationships": {"base_token": {"data": {"id": "solana_M1"}}, "dex": {"data": {"id": "pumpswap"}}}}
    included = {"solana_M1": {"attributes": {"name": "Tok", "symbol": "TOK"}}}
    mint = main.feed_upsert(pool, included)
    assert mint
    main.feed_verdict(mint, "REJECTED", "ACTIVITY")
    row = [r for r in main.scan_feed_payload() if r["mint"] == mint][0]
    assert row["verdict"] == "REJECTED" and row["buy_sell_ratio"] == 2.0 and row["liquidity"] == 5000
    db.kv_set("blacklist", {mint: "x"})
    assert main.is_blacklisted(mint)
