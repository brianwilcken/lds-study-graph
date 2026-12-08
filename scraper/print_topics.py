import os
from pathlib import Path
from gensim.models import LdaModel
from gensim import corpora

def print_model_topics(model_dir: str, top_n: int = 20):
    model_path = Path(model_dir) / "model"
    dict_path = Path(model_dir) / "dictionary"

    if not model_path.exists() or not dict_path.exists():
        print(f"Error: Could not find model or dictionary in {model_dir}")
        return

    print(f"Loading model from {model_dir}...")
    model = LdaModel.load(str(model_path))
    dictionary = corpora.Dictionary.load(str(dict_path))

    print(f"\nShowing top {top_n} words for each of the {model.num_topics} topics:\n")
    for i in range(model.num_topics):
        words = model.show_topic(i, topn=top_n)
        word_str = ", ".join([f"{w} ({p:.3f})" for w, p in words])
        print(f"Topic {i:2d}: {word_str}")

if __name__ == "__main__":
    # Change this to your model directory
    print_model_topics("models/all-talks-100v2", top_n=20)