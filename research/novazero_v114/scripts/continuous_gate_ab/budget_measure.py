"""Measure completed tree work, MPC work and decision latency on matched inputs."""
import math
import random
from statistics import median

import clock_audit as ca
from v69_runtime import dump, HERE
from v69_panel import DEST


def measure():
    rng = random.Random(4194353169)
    cfg = ca.SCENARIOS
    fixtures = {gid:ca.fixture(gid) for gid in cfg["game_ids"]}
    files = {"ladder":"source_flags", "pool_only":"edge40",
             "revised":str(DEST/"probes/revised_timed"),"paced":str(DEST/"probes/paced_timed")}
    jobs = [(gid,tier,lab) for gid in fixtures for tier in ca.TIERS for lab in ("ladder","pool_only","revised")]
    rng.shuffle(jobs)
    opens = []
    for gid,tier,lab in jobs:
        row=ca.measure(fixtures[gid],1,tier,files[lab])
        opens.append(dict(row,game=gid,tier=tier,variant=lab))
    jobs=[(gid,tier,lab) for gid in cfg["whole_replays"] for tier in ("fast_proxy","slow_proxy")
          for lab in ("ladder","revised","paced")]
    rng.shuffle(jobs)
    ticks=[]
    for gid,tier,lab in jobs:
        rows=ca.measure(fixtures[gid],0,tier,files[lab])
        ticks.extend(dict(row,game=gid,tier=tier,variant=lab) for row in rows[1:])
        print(tier,lab,gid,len(rows)-1,"ordinary decisions",flush=True)
    dump(DEST/"timing_rows.json",dict(openings=opens,ordinary=ticks))
    def stats(group,tier):
        group=list(group)
        def quant(key,f=.5):
            v=sorted(r[key] for r in group)
            return round(median(v) if f==.5 else v[math.ceil(f*len(v))-1],3)
        return dict(n=len(group),median={k:quant(k) for k in ("iterations","first_iterations","mpc_plans",
            "mpc_attempts","mpc_duplicates","mpc_rollouts","mpc_steps","qre_passes","avg_depth","emulated_output_ms")},
            median_effective_mpc_ms=round(median(r["mpc_ms"]/ca.TIERS[tier] for r in group),3),
            iters_p10_p90=[quant("iterations",.1),quant("iterations",.9)],
            output_ms_p95=quant("emulated_output_ms",.95),edge_pool_hits=sum(r["edge_stops"]>0 for r in group),
            node_pool_hits=sum(r["node_stops"]>0 for r in group),late_qre=sum(r["qre_late"] for r in group),
            exceeded_proxy_deadline=sum(r["emulated_output_ms"]>(1000 if r["turn"]==1 else 75) for r in group))
    def group(rows):
        output={}
        for tier in sorted({r["tier"] for r in rows}):
            output[tier]={lab:stats((r for r in rows if r["tier"]==tier and r["variant"]==lab),tier)
                          for lab in sorted({r["variant"] for r in rows})}
        return output
    paired={}
    for tier in ("fast_proxy","slow_proxy"):
        by={(r["game"],r["turn"],r["variant"]):r for r in ticks if r["tier"]==tier}
        values=[]
        for (gid,turn,lab),v in by.items():
            if lab!="paced":continue
            ref=by[gid,turn,"revised"]
            values.append({k:v[k]-ref[k] for k in ("iterations","mpc_plans","mpc_steps","qre_passes","emulated_output_ms")})
        paired[tier]={k:median(d[k] for d in values) for k in values[0]}
    report=dict(source_submission=41943531,shares=ca.TIERS,
        method="Single worker, interleaved runs. Exact recorded checkpoint layouts and recorded previous drive commands. Each replay carries the respective variant's own tree. The CPU tiers are local time scaling; wall-clock counts include normal scheduling noise.",
        opening_game_ids=cfg["game_ids"],ordinary_game_ids=cfg["whole_replays"],
        openings=group(opens),ordinary=group(ticks),median_matched_paced_minus_revised=paired)
    dump(HERE.parents[1]/"results/gen7b18_v69_search_time.json",report)
    print("search report complete",flush=True)


if __name__=="__main__":
    measure()
