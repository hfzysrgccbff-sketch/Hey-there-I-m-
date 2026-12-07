import pnl_card


def test_all_six_editions_render_valid_jpeg():
    expected = {"Red Edition", "Classic", "Premium", "Legendary", "Mythic", "Godlike"}
    assert set(pnl_card.EDITIONS) == expected
    for edition in sorted(expected):
        image = pnl_card.render(
            "DEMO TOKEN", "DEMO", 247.8, "Premium",
            "DEMO ONLY", "preview", None, 124.7, edition,
        )
        assert image.startswith(b"\xff\xd8")
        assert len(image) > 10_000


def test_unknown_edition_falls_back_to_classic():
    image = pnl_card.render("DEMO", "DMO", 12, "Classic", "DEMO", "preview", edition="not-a-style")
    assert image.startswith(b"\xff\xd8")
