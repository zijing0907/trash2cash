"""Phase 5b: a retrained model replaces the served one only if it does better on photos neither model trained on.

The photos are the holdout groups of reviewed, donated photos (review.py keeps one group of near copies in five out
of every training download). Both models answer each photo the way a scan without zoom is answered (ml-service
/evaluate); this module scores the answers against the reviewed labels and applies the rule below. Nothing is
swapped automatically: a person copies the files, so a bad model never goes live by accident.

The rule, all of it needed for "pass":
- at least MIN_PHOTOS holdout photos, or a difference could be luck;
- macro F1 (every class counts the same) up by at least MIN_GAIN;
- accuracy not lower;
- the right bin at least as often (a wrong bin is the mistake that matters to a resident);
- no class with MIN_CLASS_PHOTOS or more photos loses more than MAX_CLASS_DROP of its recall;
- a full training run: notebook 04's QUICK_RUN only checks the pipeline, so its model can never pass.
"""

from collections import Counter

MIN_PHOTOS = 30
MIN_GAIN = 0.01
MIN_CLASS_PHOTOS = 5
MAX_CLASS_DROP = 0.10
CHANGED_SHOWN = 60  # photos one model got right and the other wrong, kept in the report for a person to look at


def scores(truth: list[str], answers: list[dict], bins: dict[str, str]) -> dict:
    """Accuracy, macro F1 over the classes in `truth`, recall per class, and how often the answered bin is the true
    class's bin. `answers` are ml-service /evaluate results for one model: {"class", "confidence", "top_bin"}."""
    said = [a["class"] for a in answers]
    support = Counter(truth)
    hits = Counter(t for t, s in zip(truth, said, strict=True) if t == s)
    answered = Counter(said)
    f1s, recall = [], {}
    for c in sorted(support):
        r = hits[c] / support[c]
        p = hits[c] / answered[c] if answered[c] else 0.0
        recall[c] = r
        f1s.append(2 * p * r / (p + r) if p + r else 0.0)
    n = len(truth)
    pairs = list(zip(truth, answers, strict=True))
    right_bin = sum(a["top_bin"] is not None and a["top_bin"] == bins.get(t) for t, a in pairs)
    return {
        "accuracy": sum(hits.values()) / n if n else 0.0,
        "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0,
        "bin_accuracy": right_bin / n if n else 0.0,
        "recall": recall,
    }


def judge(current: dict, candidate: dict, support: dict[str, int], quick_run: bool = False) -> tuple[str, list[dict]]:
    """("pass" / "fail" / "not_enough", the rules with what each found). Scores from `scores`."""
    n = sum(support.values())
    judged = sorted(c for c, k in support.items() if k >= MIN_CLASS_PHOTOS)
    dropped = [
        {"class": c, "photos": support[c], "current": current["recall"][c], "candidate": candidate["recall"][c]}
        for c in judged
        if candidate["recall"][c] < current["recall"][c] - MAX_CLASS_DROP - 1e-9
    ]
    rules = [
        {"rule": "photos", "ok": n >= MIN_PHOTOS, "found": n, "need": MIN_PHOTOS},
        {"rule": "macro_f1", "ok": candidate["macro_f1"] >= current["macro_f1"] + MIN_GAIN - 1e-9,
         "current": current["macro_f1"], "candidate": candidate["macro_f1"], "need": MIN_GAIN},
        {"rule": "accuracy", "ok": candidate["accuracy"] >= current["accuracy"] - 1e-9,
         "current": current["accuracy"], "candidate": candidate["accuracy"]},
        {"rule": "bin_accuracy", "ok": candidate["bin_accuracy"] >= current["bin_accuracy"] - 1e-9,
         "current": current["bin_accuracy"], "candidate": candidate["bin_accuracy"]},
        {"rule": "classes", "ok": not dropped, "judged": judged, "dropped": dropped, "need": MAX_CLASS_DROP,
         "too_few": sorted(c for c in support if c not in judged), "min_photos": MIN_CLASS_PHOTOS},
        {"rule": "full_run", "ok": not quick_run},
    ]  # fmt: skip
    if not rules[0]["ok"]:
        return "not_enough", rules
    return ("pass" if all(r["ok"] for r in rules) else "fail"), rules
