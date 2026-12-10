"""Source excerpts and a small graph for testing the workspace."""

QUESTION = "How have conference speakers used 1 Nephi 3:7 to teach obedience?"

COLLECTIONS = {
    "book-of-mormon": "Book of Mormon",
    "general-conference": "General Conference",
}

PASSAGES = {
    "nephi": {
        "id": "nephi", "title": "1 Nephi 3:7", "collection": "book-of-mormon",
        "detail": "Book of Mormon · 1 Nephi",
        "quote": "I will go and do the things which the Lord hath commanded",
        "url": "https://www.churchofjesuschrist.org/study/scriptures/bofm/1-ne/3?lang=eng#p7",
        "terms": "nephi obedience commandment prepared way faith",
    },
    "eyring": {
        "id": "eyring", "title": "Gathering the Family of God", "collection": "general-conference",
        "detail": "Henry B. Eyring · April 2017",
        "quote": "We gain strength to do what He asks through our faith",
        "url": "https://www.churchofjesuschrist.org/study/general-conference/2017/04/gathering-the-family-of-god?lang=eng",
        "terms": "family history service obedience strength conference speaker eyring faith",
    },
    "cook": {
        "id": "cook", "title": "Just Keep Going—with Faith", "collection": "general-conference",
        "detail": "Carl B. Cook · April 2023",
        "quote": "Some of my heroes in the scriptures include Caleb … Job … and Nephi",
        "url": "https://www.churchofjesuschrist.org/study/general-conference/2023/04/13cook?lang=eng",
        "terms": "perseverance endurance difficulty challenges heroes carl cook",
    },
}

NODES = {
    "nephi": {"id": "nephi", "label": "1 Nephi 3:7", "kind": "scripture", "x": 20, "y": 119},
    "obedience": {"id": "obedience", "label": "Obedience", "kind": "topic", "x": 298, "y": 125},
    "eyring": {"id": "eyring", "label": "Henry B. Eyring", "kind": "talk", "x": 153, "y": 23},
    "cook": {"id": "cook", "label": "Carl B. Cook", "kind": "talk", "x": 154, "y": 223},
    "faith": {"id": "faith", "label": "Faith", "kind": "topic", "x": 337, "y": 44},
}

EDGES = [
    {"id": "nephi-obedience", "source": "nephi", "target": "obedience", "label": "illustrates",
     "evidence": ["nephi"]},
    {"id": "eyring-nephi", "source": "eyring", "target": "nephi", "label": "cites",
     "evidence": ["eyring"]},
    {"id": "cook-nephi", "source": "cook", "target": "nephi", "label": "cites",
     "evidence": ["cook"]},
    {"id": "eyring-faith", "source": "eyring", "target": "faith", "label": "emphasizes",
     "evidence": ["eyring"]},
]

EXPLANATION = [
    {
        "text": "Nephi’s response ties obedience to trust that God will prepare a way. "
                "Henry B. Eyring applies that promise to family history service, connecting faith with "
                "the strength to do what the Lord asks.",
        "citations": ["nephi", "eyring"],
    },
    {
        "text": "Carl B. Cook cites the same verse while encouraging people facing challenges to "
                "keep going with faith. His talk uses Nephi as an example of perseverance.",
        "citations": ["cook"],
    },
]
