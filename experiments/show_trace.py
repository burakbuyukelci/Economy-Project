"""İz kaydını (trace JSON) OKUNAKLI gösterir: yapay zekânın cevabı ve Python'un hesabı AYRI bölümlerde.

    python -m experiments.show_trace reports/traces/scenario_2_weekday.json
    python -m experiments.show_trace reports/traces/scenario_2_weekday.json --part ai        # yalnızca yapay zekâ bölümü
    python -m experiments.show_trace reports/traces/scenario_2_weekday.json --part python    # yalnızca Python bölümü
    python -m experiments.show_trace reports/traces --out reports/traces/okunur             # klasördeki tüm kayıtlar -> .txt

Bu komut kaydı DEĞİŞTİRMEZ, yeniden hesaplama yapmaz, model çağırmaz, ağ kullanmaz; yalnızca JSON'daki alanları okuyup başlıklarla basar.
Hiçbir sayı türetilmez; Python bölümü `tool_calls[].output.results` alanının kısaltılmış (uzun listeler ilk öğelerle) gösterimidir.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HARNESS_ONLY = {"check_data_quality", "build_evidence_bundle"}
SKIP_KEYS = {"events", "trade_log", "points", "series_points", "per_ticker"}   # çok uzun, Python bölümünde "(kısaltıldı)" olarak anılır
NL = chr(10)
MAX_ITEMS = 3
MAX_DEPTH = 6


def shorten(obj: Any, depth: int = 0) -> Any:
    """Uzun listeleri ilk MAX_ITEMS öğeyle, çok derin/uzun alanları '...' ile kısaltır (değerleri DEĞİŞTİRMEZ)."""
    if isinstance(obj, dict):
        if depth >= MAX_DEPTH:
            return "{...}"
        out = {}
        for k, v in obj.items():
            out[k] = f"(kısaltıldı: {len(v)} öğe, tam hâli JSON'da)" if k in SKIP_KEYS and isinstance(v, (list, dict)) and len(v) > MAX_ITEMS else shorten(v, depth + 1)
        return out
    if isinstance(obj, list):
        if depth >= MAX_DEPTH:
            return "[...]"
        head = [shorten(x, depth + 1) for x in obj[:MAX_ITEMS]]
        return head + [f"... {len(obj) - MAX_ITEMS} öğe daha"] if len(obj) > MAX_ITEMS else head
    return obj


def compact(obj: Any, indent: int = 0) -> str:
    """İçinde başka sözlük/liste olmayan sözlük ve listeleri TEK satırda, diğerlerini girintili yazar (okunaklı, kısa)."""
    pad = " " * indent
    if isinstance(obj, dict):
        if not any(isinstance(v, (dict, list)) for v in obj.values()):
            return pad + ", ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in obj.items())
        lines = []
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{pad}{k}:")
                lines.append(compact(v, indent + 2))
            else:
                lines.append(f"{pad}{k}: {json.dumps(v, ensure_ascii=False)}")
        return NL.join(lines)
    if isinstance(obj, list):
        if not any(isinstance(v, (dict, list)) for v in obj):
            return pad + json.dumps(obj, ensure_ascii=False)
        return NL.join(f"{pad}-" + compact(v, indent + 2).lstrip() if isinstance(v, (dict, list)) else f"{pad}- {json.dumps(v, ensure_ascii=False)}" for v in obj)
    return pad + json.dumps(obj, ensure_ascii=False)


def _line(ch: str = "=") -> str:
    return ch * 78


def _title(text: str) -> str:
    return f"\n{_line()}\n{text}\n{_line()}"


def render(trace: dict[str, Any], part: str = "all") -> str:
    out: list[str] = []
    q = (trace.get("question") or "").split("\n", 1)
    mdl, gen, tim = trace.get("model") or {}, trace.get("generation") or {}, trace.get("timing") or {}
    fa, au = trace.get("final_answer") or {}, trace.get("audit") or {}
    out.append(_title(f"SENARYO: {trace.get('scenario') or '-'}   |   analiz tarihi (as_of): {trace.get('as_of')}"))
    out.append("SORU:\n" + (q[-1] if q else ""))
    out.append(f"\nModel: {mdl.get('name')} (sürüm {mdl.get('version')}) | sıcaklık {gen.get('temperature')} | seed {gen.get('seed')} | bağlam {gen.get('num_ctx')}")
    out.append(f"Zaman: {tim.get('started_at')} → {tim.get('finished_at')} ({tim.get('duration_s')} sn) | model turu: {len(trace.get('model_turns') or [])} | durum: {trace.get('status')}")

    if part in ("all", "ai"):
        out.append(_title("1) YAPAY ZEKÂ (MODEL) NE YAZDI?   [bu metni model üretti]"))
        out.append(f"Cevabın kaynağı: {fa.get('source')}   (model = cevabı modelin kendisi yazdı; harness_fallback = sistemin hazır güvenli metni)")
        out.append("")
        out.append(fa.get("text") or "(cevap yok)")
        out.append("")
        out.append(f"Modelin çağırdığı araçlar ve yazdığı parametreler:")
        for c in trace.get("tool_calls") or []:
            if c.get("caller") != "model" or c.get("status") == "REJECTED_BY_HARNESS":
                continue
            p = {k: v for k, v in (c.get("params") or {}).items() if k not in ("transaction_cost_bps", "slippage_bps")}
            out.append(f"  - {c.get('tool')}: {json.dumps(shorten(p), ensure_ascii=False)}")
        iv = trace.get("harness_interventions") or []
        if iv:
            out.append("\nHarness'in modelin çağrısında yaptığı düzeltmeler (yalnızca biçim hatası; orijinal kayıtlı):")
            for i in iv:
                for n in i.get("notes") or []:
                    out.append(f"  * {n}")

    if part in ("all", "python"):
        out.append(_title("2) PYTHON (ARAÇLAR) NE HESAPLADI?   [bu sayıları Python üretti, model değil]"))
        out.append("Alan adları İngilizcedir (ör. n_trigger_weeks = tetik hafta sayısı). Uzun listeler kısaltıldı; tam hâli JSON'da.")
        for c in trace.get("tool_calls") or []:
            if c.get("status") == "REJECTED_BY_HARNESS" or not c.get("output"):
                continue
            name = c.get("tool")
            if name in HARNESS_ONLY and name != "check_data_quality":
                continue
            who = "modelin çağırdığı" if c.get("caller") == "model" else "harness'in çalıştırdığı"
            env = c["output"]
            out.append(f"\n--- {name}  ({who}; durum {env.get('status')}; {c.get('ts')}) ---")
            dr = c.get("date_range")
            if dr:
                out.append(f"tarih aralığı: {json.dumps(dr, ensure_ascii=False)}")
            if name == "check_data_quality":
                res = env.get("results") or {}
                out.append(f"kapı sonucu: {res.get('gate_status')} | neden: {res.get('gate_reason')}")
                continue
            out.append(f"olay sayısı (n_events): {env.get('n_events')} | ufku dolmamış dışlanan: {env.get('n_excluded_incomplete_horizon')}")
            out.append(compact(shorten(env.get("results"))))
            for w in env.get("warnings") or []:
                out.append(f"  uyarı: {str(w)[:230]}")

    if part == "all":
        out.append(_title("3) HARNESS (DENETİM KATMANI) NE DEDİ?"))
        out.append(f"Politika etiketi: {au.get('policy_label')} (kural {au.get('rule_id')}) | modelin yazdığı etiket: {fa.get('action')}")
        out.append(f"Cevaptaki sayı iddiası: {au.get('n_number_claims')} | araçta olmayan (halüsinasyon): {au.get('n_hallucinated')} | kanıtsız: {au.get('n_unevidenced')} | geçersiz araç çağrısı: {au.get('n_invalid_calls')}")
        out.append("NOT: 'halüsinasyon 0' yalnızca sayıların araç çıktısında VAR olduğunu gösterir; doğru alana/ufka yazıldığını denetlemez.")
        rep = trace.get("reproducibility") or {}
        out.append(f"Veri sürümü: {rep.get('data_versions')} | kod: {str(rep.get('code_commit'))[:8]}")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="İz kaydını okunaklı göster")
    ap.add_argument("path", help="iz kaydı JSON'u ya da bunları içeren klasör")
    ap.add_argument("--part", choices=("all", "ai", "python"), default="all")
    ap.add_argument("--out", default=None, help="verilirse ekrana değil bu klasöre .txt olarak yazar")
    args = ap.parse_args(argv)
    src = Path(args.path)
    files = sorted(src.glob("scenario_*_*.json")) if src.is_dir() else [src]
    if not files:
        print("iz kaydı bulunamadı", file=sys.stderr)
        return 2
    for f in files:
        try:
            trace = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"okunamadı: {f}: {exc}", file=sys.stderr)
            return 2
        if trace.get("format") != "cse481-trace-1":
            print(f"bu bir iz kaydı değil (format alanı yok): {f}", file=sys.stderr)
            return 2
        text = render(trace, args.part)
        if args.out:
            d = Path(args.out)
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{f.stem}.txt").write_text(text, encoding="utf-8")
            print(f"yazıldı: {d / (f.stem + '.txt')}")
        else:
            try:
                sys.stdout.reconfigure(encoding="utf-8")
            except AttributeError:  # pragma: no cover
                pass
            print(text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
