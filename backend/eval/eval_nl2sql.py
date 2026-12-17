"""
Measure NL-to-SQL execution accuracy on the gold question set (RQ2).

Run from the repository root (needs Ollama running or an OpenRouter key):
    python backend/eval/eval_nl2sql.py
    python backend/eval/eval_nl2sql.py --mode full     # rules first, then SQL
    python backend/eval/eval_nl2sql.py --out results.csv

A prediction is correct when its result rows equal the gold query's rows
(order ignored unless the gold query has ORDER BY; column names and column
order ignored; numbers compared after rounding to 2 decimals). This is the
"execution accuracy" metric used by Spider and BIRD.
"""

import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))

import analytics  # noqa: E402
import copilot  # noqa: E402
import llm  # noqa: E402
import nl2sql  # noqa: E402
from cleaning import clean_dataset  # noqa: E402
from ingest import read_upload  # noqa: E402
from schema_detect import detect_roles  # noqa: E402


def load_dataset(path):
    raw, _ = read_upload(path.read_bytes(), path.name)
    columns = detect_roles(raw)
    clean, _, _ = clean_dataset(raw, columns)
    return analytics.standardize(clean, columns)


def normalize(rows, ordered):
    def cell(v):
        if v is None:
            return "NULL"
        if isinstance(v, (int, float)):
            return f"{round(float(v), 2):.2f}"
        return str(v).strip().lower()

    result = [tuple(sorted(cell(v) for v in row)) for row in rows]
    return result if ordered else sorted(result)


def rule_is_correct(text, expected):
    """Rule answers are sentences: every value of the gold row must be in them."""
    if len(expected) != 1:
        return False
    text = text.replace(",", "").lower()
    return all(
        re.search(rf"(?<![\w.]){re.escape(f'{v:.0f}' if isinstance(v, (int, float)) else str(v).lower())}(?!\w)", text)
        for v in expected[0]
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", default=str(HERE / "gold_questions.json"))
    parser.add_argument("--mode", choices=["sql", "full"], default="sql",
                        help="sql = NL-to-SQL only; full = Copilot (rules, then SQL)")
    parser.add_argument("--out", help="write per-question results to this CSV")
    parser.add_argument("--pause", type=float, default=0,
                        help="seconds to wait between questions, for hosted models with "
                             "a rate limit; also retries a busy model (not timed)")
    args = parser.parse_args()
    llm.CHAIN = llm.CHAIN[:1]  # one score must come from one model

    gold = json.loads(Path(args.gold).read_text(encoding="utf-8"))
    datasets = {}  # path -> (standardized data, sqlite connection)

    def dataset_for(q):
        path = q.get("dataset", gold["dataset"])
        if path not in datasets:
            s = load_dataset(ROOT / path)
            datasets[path] = (s, nl2sql.build_database(s)[0])
        return path, *datasets[path]

    print(f"Model: {llm.LLM_MODEL} ({llm.CHAIN[0]}) · mode: {args.mode} · {len(gold['questions'])} questions\n")
    results = []
    for q in gold["questions"]:
        path, s, conn = dataset_for(q)
        expected = conn.execute(q["gold_sql"]).fetchall()
        ordered = "order by" in q["gold_sql"].lower() and "limit 1" not in q["gold_sql"].lower()

        if results:
            time.sleep(args.pause)
        tries = 4 if args.pause else 1
        for attempt in range(1, tries + 1):
            start = time.time()
            try:
                if args.mode == "sql":
                    answer = nl2sql.answer_with_sql(q["question"], s)
                else:
                    answer = copilot.answer(q["question"], s)
                break
            except llm.ModelUnavailable as error:
                print(f"Model not available: {error}", flush=True)
                if attempt == tries:
                    return 1
                time.sleep(30 * attempt)
        seconds = time.time() - start

        predicted_sql = (answer or {}).get("sql")
        if answer and predicted_sql:
            got = conn.execute(predicted_sql).fetchall()
            correct = normalize(got, ordered) == normalize(expected, ordered)
        elif answer and answer.get("source") == "rule" and args.mode == "full":
            correct = rule_is_correct(answer["answer"], expected)
        else:
            correct = False

        mark = "✓" if correct else "✗"
        print(f"{mark} [{q['difficulty']:<6}] {seconds:5.1f}s  {q['question']}")
        if correct is False:
            print(f"      gold:      {q['gold_sql']}")
            print(f"      predicted: {predicted_sql}")
        results.append({
            "id": q["id"], "dataset": Path(path).name, "difficulty": q["difficulty"], "type": q["type"],
            "question": q["question"], "correct": correct,
            "seconds": round(seconds, 1), "source": (answer or {}).get("source"),
            "gold_sql": q["gold_sql"], "predicted_sql": predicted_sql,
        })

    scored = [r for r in results if r["correct"] is not None]
    accuracy = sum(r["correct"] for r in scored) / max(len(scored), 1)
    times = sorted(r["seconds"] for r in results)
    print(f"\nExecution accuracy: {sum(r['correct'] for r in scored)}/{len(scored)} = {accuracy:.0%}")
    for level in ("easy", "medium", "hard"):
        group = [r for r in scored if r["difficulty"] == level]
        if group:
            print(f"  {level:<6} {sum(r['correct'] for r in group)}/{len(group)}")
    for name in dict.fromkeys(r["dataset"] for r in scored):
        group = [r for r in scored if r["dataset"] == name]
        print(f"  {name:<26} {sum(r['correct'] for r in group)}/{len(group)}")
    print(f"Median time: {times[len(times) // 2]:.1f}s · slowest: {times[-1]:.1f}s")

    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(results[0]))
            writer.writeheader()
            writer.writerows(results)
        print(f"Saved {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
