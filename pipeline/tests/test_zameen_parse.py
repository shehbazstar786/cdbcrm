import pathlib

import zameen_parse as z

FIX = pathlib.Path(__file__).parent / "fixtures"


def test_parse_project():
    p = z.parse_project((FIX / "zameen_project.html").read_text(), "https://www.zameen.com/new-projects/zameen_aurum-1828/")
    assert p["name"] == "Zameen Aurum" and p["city"] == "Lahore"
    assert abs(p["lat"] - 31.49824) < 1e-6 and abs(p["lng"] - 74.335335) < 1e-6
    assert p["kind"] == "apartment" and p["approval"] == "LDA"
    beds = {u["bhk"]: u for u in p["configs"]["units"]}
    assert beds[1]["sqft"] == 640 and beds[3]["sqft"] == 1271
    assert p["configs"]["by_bhk"][3]["price_min"] == 53515790
    assert "Swimming Pool" in p["amenities"] and not any(a.startswith("Nearby") for a in p["amenities"])


def test_units_and_kinds():
    assert z.to_sqft(5, "Marla") == 1125 and z.to_sqft(1, "kanal") == 4500 and z.to_sqft(100, "square_yards") == 900
    assert z.kind_for_type("Houses") == "villa" and z.kind_for_type("Plots") == "plot" and z.kind_for_type("Shops") == "commercial"


def test_no_data_page():
    assert z.parse_project("<html><title>Security check | Zameen</title></html>", "x") is None


def test_list_markdown():
    md = ("**Zameen Jade** \\\n\\\n**Main Canal Bank Road, Lahore**\\\nFlats](https://www.zameen.com/new-projects/zameen_jade-2388/)\n"
          "Showing1 - 12of210projects found inLahore")
    cards, total = z.parse_list_markdown(md)
    assert total == 210 and cards[0]["name"] == "Zameen Jade" and cards[0]["url"].endswith("-2388/")
