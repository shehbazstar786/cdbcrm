import graana_parse as g
import lahore_societies as ls


def test_names_match_without_generic_words():
    assert ls.key("Al-Hafeez Garden Phase-II") == ls.key("Al Hafeez Gardens Phase 2")
    assert ls.key("Sukh Chayn Gardens Housing Scheme") == ls.key("Sukh Chayn Garden")
    assert ls.key("Canal Villas LSD") != ls.key("Canal Colony")


def test_lda_names_are_cleaned():
    assert ls.clean_lda_name("Abdullah Garden LSD,") == "Abdullah Garden"
    assert ls.title("AL HAMRA TOWN") == "AL Hamra Town" or ls.title("AL HAMRA TOWN").lower() == "al hamra town"


def test_graana_sizes():
    assert g.to_sqft(5, "marla") == 1125 and g.to_sqft(1, "kanal") == 4500 and g.to_sqft(900, "Sq. Ft.") == 900


def test_graana_search_page_keeps_no_personal_data():
    html = ('<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"propertiesCount":1,"properties":[{"id":"7","purpose":"rent",'
            '"subtype":"flat","areaId":9,"area":{"id":9,"name":"Johar Town"},"city":{"id":2},"price":"55000.00","size":5,"sizeUnit":"marla",'
            '"bed":2,"bath":2,"phone":"300000000","name":"Someone","createdAt":"2026-12-01T00:00:00Z"}]}}}</script>'
            'https://www.graana.com/property/5-marla-flat-rent-johar-town-lahore-7/')
    ls_, n = g.parse_search(html)
    assert n == 1 and ls_[0]["purpose"] == "rent" and ls_[0]["beds"] == 2 and ls_[0]["sqft"] == 1125
    assert ls_[0]["url"].endswith("-7/") and "phone" not in ls_[0] and "name" not in ls_[0]
