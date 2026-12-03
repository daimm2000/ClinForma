import importlib.util
import json
import sys

from clinforma.paths import REPO_ROOT

spec = importlib.util.spec_from_file_location("sample_questions", REPO_ROOT / "scripts" / "sample_questions.py")
sq = importlib.util.module_from_spec(spec)
sys.modules["sample_questions"] = sq
spec.loader.exec_module(sq)


def test_questions_and_stratified_sample(tmp_path, monkeypatch, capsys):
    runs = tmp_path / "runs"
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(runs))
    rows = []
    for i, system in enumerate(["single", "fixed", "adaptive"] * 2):
        run_id = f"r{i}"
        (runs / run_id).mkdir(parents=True)
        qs = [{"draft": {"key": "outcome.boundary", "question": f"Q{i}{j} | day 30?"}, "answer": f"A{i}{j}"}
              for j in range(3)]
        (runs / run_id / "state.json").write_text(json.dumps({"questions": qs}))
        rows.append({"run_id": run_id, "system": system, "task_id": "t", "run_index": i // 3,
                     "asked_matched": {"outcome.boundary": "outcome.boundary"}})
    batch = tmp_path / "batch"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    qs = sq.questions(batch)
    assert len(qs) == 18 and qs[0]["matched"] == "outcome.boundary"
    picked = sq.sample(qs, 7, seed=1)
    assert [q["system"] for q in picked].count("adaptive") == 3 and len(picked) == 7
    assert picked == sq.sample(qs, 7, seed=1)
    assert sq.main([str(batch), "--n", "4"]) == 0
    out = capsys.readouterr().out
    assert out.count("| outcome.boundary") == 0 and out.count("`outcome.boundary` (`outcome.boundary`)") == 4
    assert "Q" in out and " / day 30?" in out
