from scraper.study_ui.app import PreviewRequest, SearchRequest, _search, deletion_preview
from scraper.study_ui.sample import QUESTION


def test_graph_expansion_finds_additional_sample_passage_and_honors_source_filter():
    direct = _search(SearchRequest(question=QUESTION, expand=False))
    full = _search(SearchRequest(question=QUESTION))
    restricted = _search(SearchRequest(question=QUESTION, collections=["book-of-mormon"]))

    assert [passage["id"] for passage in direct["passages"]] == ["nephi", "eyring"]
    assert [passage["id"] for passage in full["passages"] if passage["origin"] == "graph"] == ["cook"]
    assert [passage["id"] for passage in restricted["passages"]] == ["nephi"]
    assert all(paragraph["citations"] == ["nephi"] for paragraph in restricted["explanation"])


def test_preview_prunes_the_orphan_topic_and_keeps_the_source_node():
    request = PreviewRequest(kind="edge", id="nephi-obedience")
    preview = deletion_preview(request)

    assert preview["nodes"] == ["Obedience"]
    assert preview["edges"] == ["1 Nephi 3:7 → Obedience"]
    assert preview["evidence_links"] == 1
    assert deletion_preview(request) == preview
