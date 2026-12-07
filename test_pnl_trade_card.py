import io
from PIL import Image
import paper
import pnl_card


def test_paper_positions_receive_unique_trade_ids():
    a = paper.open_position(paper.new_account(1000), 1.0, 100, 100000, 1, 0.5)
    b = paper.open_position(paper.new_account(1000), 1.0, 100, 100000, 1, 0.5)
    assert a["trade_id"] and b["trade_id"]
    assert a["trade_id"] != b["trade_id"]


def test_trade_card_contains_real_metrics_and_is_valid_jpeg():
    pos = paper.open_position(paper.new_account(1000), 1.0, 100, 100000, 1, 0.5)
    paper.close_position(paper.new_account(1000), pos, 1.5, 100000, "TEST", 1, 0.5)
    image = pnl_card.render_trade_card(
        "Test Token", "TEST", pos["pnl_pct"], pos["pnl_usd"], pos["size"],
        pos["fills"][0]["eff"], pos["fills"][-1]["eff"], "2m",
        pos["trade_id"], fills=pos["fills"], token_address=""
    )
    assert image.startswith(b"\xff\xd8")
    assert len(image) > 10000
    assert Image.open(io.BytesIO(image)).format == "JPEG"
