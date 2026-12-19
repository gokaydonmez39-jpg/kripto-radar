"""Isolated, private advisory NEON for complete scans with missing symbols.
No network, delivery, full EOD or AL authority; full NEON is untouched.
"""
from bisect import bisect_left, bisect_right
from decimal import Decimal, ROUND_HALF_UP, ROUND_FLOOR, ROUND_CEILING
import math

def evaluate(snapshot, master, raw, *, expected_policy_sha, now_utc, source_event):
    import neon_shadow_v3 as n
    import runner
    need=n.require
    need(type(snapshot) is dict, "PARTIAL_SNAPSHOT")
    asof=snapshot.get("asof_et")
    scope=n.scope_digest(master, asof)
    total=runner.scope_size(asof)
    need(source_event=="schedule" and type(expected_policy_sha) is str and
         n.SHA.fullmatch(expected_policy_sha), "PARTIAL_ORIGIN")
    need(snapshot.get("schema")==runner.SCHEMA and
         snapshot.get("feed")=="ALPACA_IEX_DAILY_ONE_EXCHANGE" and
         snapshot.get("scope_sha256")==scope and
         snapshot.get("analysis_fingerprint_sha256")==expected_policy_sha,
         "PARTIAL_IDENTITY")
    need(snapshot.get("not_broker") is True and snapshot.get("auto_trading") is False and
         type(snapshot.get("orders_sent")) is int and snapshot["orders_sent"]==0 and
         snapshot.get("coverage_complete") is True and
         snapshot.get("partial_scan") is False and
         snapshot.get("valid_data_coverage_complete") is False and
         snapshot.get("new_signal_publishable") is False and snapshot.get("failed_groups")==[],
         "PARTIAL_GLOBAL_GUARD")
    for key,val in (("requested_symbols",total),("processed_symbols",total),("remaining_symbols",0)):
        need(type(snapshot.get(key)) is int and snapshot[key]==val,"PARTIAL_COUNTS")
    rows=snapshot.get("rows")
    need(type(rows) is list and len(rows)==total and all(type(r) is dict and
         r.get("asof_et")==asof and type(r.get("symbol")) is str and
         r.get("decision") in ("AL","IZLE","ELE","VERI_YETERSIZ") for r in rows), "PARTIAL_ROWS")
    original={r["symbol"]:r for r in rows}
    need(len(original)==total and set(original)==set(master), "PARTIAL_SCOPE")
    counts=snapshot.get("counts")
    expected={"START":total,"TEKNIK_AL_ADAYI":0,"YAKIN_IZLE":0,"ELE":0,"VERI_YETERSIZ":0}
    for r in rows:
        expected[{"AL":"TEKNIK_AL_ADAYI","IZLE":"YAKIN_IZLE","ELE":"ELE","VERI_YETERSIZ":"VERI_YETERSIZ"}[r["decision"]]]+=1
    need(type(counts) is dict and all(type(counts.get(k)) is int and counts[k]==v for k,v in expected.items()),"PARTIAL_COUNTS")
    missing=expected["VERI_YETERSIZ"]
    need(0<missing<total and type(snapshot.get("valid_data_symbols")) is int and
         snapshot["valid_data_symbols"]==total-missing and
         type(snapshot.get("insufficient_data_symbols")) is int and snapshot["insufficient_data_symbols"]==missing,
         "PARTIAL_COUNTS")
    need(type(raw) is dict and set(raw)<=set(master),"PARTIAL_RAW_SCOPE")
    dates=n.session_dates(asof,now_utc)
    measurements={}
    for sym in master:
        row=original[sym]
        if row["decision"]=="VERI_YETERSIZ":
            continue
        # Without the captured original bars, the allegedly valid row is not
        # independently verifiable. Hold the partial payload instead of hiding drift.
        need(sym in raw,"PARTIAL_VALID_RAW_MISSING")
        m=n.indicators(n.validated_bars(sym,raw[sym],dates))
        n.compare_snapshot(row,m)
        need(math.isfinite(m["return20"]),"PARTIAL_RETURN")
        measurements[sym]=m
    returns=sorted(m["return20"] for m in measurements.values())
    output=[]
    for sym,m in measurements.items():
        below=bisect_left(returns,m["return20"])
        ties=bisect_right(returns,m["return20"])-below-1
        known=Decimal(below)+Decimal(ties)/2
        # Each missing member can contribute between zero and one to the
        # full-universe midrank. Keep the original full denominator.
        lo=Decimal(100)*known/Decimal(total-1)
        hi=Decimal(100)*(known+missing)/Decimal(total-1)
        facts={"trend":25.*sum((m["close"]>m["sma20"],m["sma20"]>m["sma50"],
                 m["sma20"]>m["older_sma20"],m["close"]>m["prior_high20"])),
               "momentum":n.clamp(100.-2.5*abs(m["rsi14"]-60.)),
               "volatility_safety":n.clamp(100*(1.-(2*m["atr14"]/m["close"])/.08)),
               "continuity":m["continuity"]}
        need(all(math.isfinite(v) and 0<=v<=100 for v in facts.values()),"PARTIAL_FACTORS")
        independent=sum(Decimal(str(round(v,4)))*Decimal(n.WEIGHTS[k]) for k,v in facts.items())
        def score(relative, direction):
            relative=relative.quantize(Decimal(".0001"),rounding=direction)
            return str((independent+relative*Decimal(n.WEIGHTS["relative_strength"])).quantize(Decimal(".01"),rounding=ROUND_HALF_UP))
        output.append({"symbol":sym,"source_decision_research_only":original[sym]["decision"],
                       "score_lower":score(lo,ROUND_FLOOR),"score_upper":score(hi,ROUND_CEILING),
                       "full_rank":None,"trade_authority":False})
    return {"schema":"XRAY_NEON_PARTIAL_PRIVATE_V1","asof_et":asof,"scope_sha256":scope,
            "policy_sha256":expected_policy_sha,"source_event":source_event,
            "master":total,"scored":len(output),"missing":missing,
            "quarantined_symbols":sorted(set(master)-set(measurements)),
            "rows":sorted(output,key=lambda r:r["symbol"]),"full_final":False,
            "production_decision_authority":False,"orders_sent":0,"notification_sent":False}
