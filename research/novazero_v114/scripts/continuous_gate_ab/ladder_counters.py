"""Optional replay counters on the unchanged search of ladder submission 41943531."""
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import clock_audit as ca
import physics_budget as pb
from v69_runtime import HERE, dump, digest
from v69_panel import BASE, DEST, checked_compile

TELEMETRY=BASE.with_name("novapod_gen7b_mpc8_aligned_telemetry.cpp")


def make():
    s=BASE.read_bytes()
    assert digest(BASE)==ca.DIGEST
    s=s.decode("utf8")
    s=ca.one(s,"static int played7=-1;","static int played7=-1,f7,p7;")
    s=ca.one(s,"丮:为 乻<Ջ-亄","丮:f7=i;p7=0;为 乻<Ջ-亄")
    s=ca.one(s,"}ժ.Յ=.65f*(く/2)","}p7++;ժ.Յ=.65f*(く/2)")
    s=ca.one(s,'h==Թ?puts("SHIELD"):h==Տ?puts("BOOST"):printf("%d\\n",ガ;',
              'h==Թ?printf("SHIELD"):h==Տ?printf("BOOST"):printf("%d",ガ;'
              '为 !k)printf(" i%df%dp%dt%d",i,f7,p7,(主)(10*乻));puts("");')
    units=len(s.encode("utf-16-le"))//2
    assert units<=100000
    TELEMETRY.write_text(s,encoding="utf8",newline="\n")
    return units


def check():
    units=make()
    home=DEST/"probes"
    # The independent existing audit counts every tree backup and scored plan.
    # Delay the extra timing read until after the search decision in both builds.
    src=ca.expand(TELEMETRY)
    temp=ca.one(src,"丮:f7=i;p7=0;if(", "丮:if(")
    measured=ca.one(ca.instrument(temp),"丮:firstIts=i;","丮:f7=i;p7=0;firstIts=i;")
    orig="D ь(U t=ヲ){return !targetTurn||turnNo==targetTurn?wall(t)/share:0.20*++deterministicTicks;}"
    same="D ь(U t=ヲ){return .035*++deterministicTicks;}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(pb.compile_probe,k,ca.one(v,orig,same)) for k,v in
                 [("telemetry_check",measured),("old_check",ca.instrument(ca.expand()))]]
        for f in futures:f.result()
    data=[]
    for gid in ca.SCENARIOS["game_ids"]:
        f=ca.fixture(gid);f=dict(f,feed=f["feed"][:12])
        old=ca.measure(f,0,"desktop",str(home/"old_check"));out=ca.measure(f,0,"desktop",str(home/"telemetry_check"))
        for a,b in zip(old,out,strict=True):
            fields=b["command"][0].split()
            assert fields[:3]==a["command"][0].split() and b["command"][1]==a["command"][1]
            m=re.fullmatch(r"i(\d+)f(\d+)p(\d+)t(\d+)",fields[3]);assert m and len(fields)==4
            counts=list(map(int,m.groups()))
            assert counts[:3]==[a["iterations"],a["first_iterations"],a["mpc_plans"]]
            assert counts[:3]==[b["iterations"],b["first_iterations"],b["mpc_plans"]]
            data.append(counts)
    exe=home/"telemetry_standalone.exe"
    checked_compile([ca.GCC,"-std=gnu++17","-w","-DNDEBUG","-static-libgcc","-static-libstdc++",
        TELEMETRY,"-o",exe],home)
    f=ca.fixture(ca.SCENARIOS["game_ids"][0])
    live=b"\n".join([*f["head"],*(l for row in f["frames"][:3] for l in row)])+b"\n"
    results=subprocess.run([exe],input=live,capture_output=True,env=ca.ENV,check=True).stdout.splitlines()
    assert len(results)==6 and all(len(x.split())==4-(i%2) for i,x in enumerate(results))
    example=results[2].decode().split()[3]
    # A completed ranked replay already exposes trailing command messages.
    other=ca.load_game(938965199)
    sample=next((l.split()[3] for x in other["frames"] for l in x.get("stdout","").splitlines()
                 if len(l.split())>3 and l.split()[2] in ("200","0","SHIELD","BOOST")),None)
    assert sample
    dump(HERE.parents[1]/"results/gen7b18_replay_telemetry.json",dict(
        base_submission=41943531,source_sha256=digest(TELEMETRY),utf16_units=units,
        paired_decisions=len(data),drive_command_mismatches=0,counter_mismatches=0,
        ordinary_local_example=example,standalone_turns=3,online_message_example_game=938965199,
        schema="i total completed tree iterations, f first-phase iterations, p complete two-reply MPC plans, t elapsed 0.1 ms at the first output line. No measurement of text flushing or host CPU model."))
    print("replay counters checked",len(data),"size",units,"example",example,flush=True)


if __name__=="__main__":
    check()
