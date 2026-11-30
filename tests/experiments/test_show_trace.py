"""experiments/show_trace.py: iz kaydını okunaklı gösterir; kaydı DEĞİŞTİRMEZ, sayı türetmez."""
from __future__ import annotations

import json
from pathlib import Path

from experiments import show_trace as st

TRACES = Path(__file__).resolve().parents[2] / "reports" / "traces"


def _trace():
    return json.loads((TRACES / "scenario_2_weekday.json").read_text(encoding="utf-8"))


def test_render_has_separate_ai_and_python_sections_with_real_values():
    t = _trace()
    text = st.render(t)
    assert "YAPAY ZEKÂ (MODEL) NE YAZDI" in text and "PYTHON (ARAÇLAR) NE HESAPLADI" in text and "HARNESS" in text
    assert t["final_answer"]["text"] in text                       # AI bölümü modelin metnini aynen içerir
    assert "n_weeks_complete: 85" in text and "n_trigger_weeks: 18" in text   # Python bölümü araç çıktısındaki gerçek değerler
    assert "gemma3-bist-v23" in text and "seed 42" in text


def test_parts_are_separable():
    t = _trace()
    ai, py = st.render(t, "ai"), st.render(t, "python")
    assert "PYTHON (ARAÇLAR)" not in ai and "YAPAY ZEKÂ (MODEL)" not in py
    assert t["final_answer"]["text"] not in py


def test_shorten_keeps_values_and_cuts_long_lists():
    out = st.shorten({"a": [1, 2, 3, 4, 5], "events": list(range(10)), "x": {"y": 1.5}})
    assert out["a"][:3] == [1, 2, 3] and "2 öğe daha" in out["a"][3] and "kısaltıldı" in out["events"] and out["x"]["y"] == 1.5


def test_main_does_not_modify_trace_and_rejects_other_json(tmp_path, capsys):
    f = tmp_path / "scenario_9_x.json"
    f.write_text(json.dumps({"hello": 1}), encoding="utf-8")
    assert st.main([str(f)]) == 2
    src = TRACES / "scenario_2_weekday.json"
    before = src.read_bytes()
    assert st.main([str(src), "--out", str(tmp_path / "o")]) == 0 and src.read_bytes() == before
    assert (tmp_path / "o" / "scenario_2_weekday.txt").exists()
