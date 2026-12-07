import os
import argparse, json, os, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path

NZ = Path(os.environ.get("NOVAZERO_WORK", Path(__file__).resolve().parents[1]))

def utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2

def cg_req(method, path, body=None, accept_text=False):
    tok = (Path.home() / ".config" / "codingame" / "token").read_text(encoding="utf-8").strip()
    url = f"https://www.codingame.com/api/v1{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {tok}", "User-Agent": "novapod-v113"}
    if data is not None: headers["Content-Type"] = "application/json"
    if accept_text: headers["Accept"] = "text/plain"
    for att in range(4):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", errors="replace")
        except Exception:
            if att == 3: raise
            time.sleep(2)

def cg_vm_test(code: str, tag: str):
    st, raw = cg_req("POST", "/puzzles/mad-pod-racing/test-games?wait=30",
                     {"language": "C++", "code": code, "opponents": ["default"]})
    assert st in (200, 201, 202), f"CG test POST failed: {st} {raw[:300]}"
    obj = json.loads(raw)
    tg_id = obj.get("test_game_id") or obj.get("id")
    log_txt = obj.get("log", "")
    status = obj.get("status", "")
    while status not in ("done", "failed") and not log_txt and tg_id:
        time.sleep(3)
        _, raw2 = cg_req("GET", f"/test-games/{tg_id}?wait=30", accept_text=True)
        if raw2.lstrip().startswith("{"):
            o2 = json.loads(raw2); status = o2.get("status", ""); log_txt = o2.get("log", "")
        else:
            log_txt = raw2
            if "status: done" in log_txt or "ranking:" in log_txt or "scores:" in log_txt: status = "done"
            elif "status: failed" in log_txt: status = "failed"
    bad = [kw for kw in ["error:", "did not provide 2 input lines", ": timeout!", "status: failed", "Compilation failed"] if kw in log_txt]
    print(f"CG REAL VM TEST [{tag}]: status={status} | bad={bad}", flush=True)
    for l in log_txt.splitlines()[-10:]:
        if "agents:" not in l and "nickname" not in l.lower():
            print("  ", l[:140], flush=True)
    if bad:
        print("--- ERROR LINES ---")
        for l in log_txt.splitlines():
            if "error:" in l or "warning:" in l or "timeout" in l:
                print("  ", l[:160], flush=True)
    assert status == "done" and not bad, f"CG VM test failed: status={status} bad={bad}"

def cg_submit(code: str):
    st, raw = cg_req("POST", "/puzzles/mad-pod-racing/submissions",
                     {"language": "C++", "code": code})
    print(f"CG SUBMIT status={st}: {raw[:300]}", flush=True)
    assert st in (200, 201, 202), f"CG submit failed: {st} {raw[:300]}"

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cpp", type=Path)
    ap.add_argument("--submit", action="store_true")
    args = ap.parse_args()
    code = args.cpp.read_text(encoding="utf-8")
    u16 = utf16_len(code)
    print(f"File: {args.cpp.name} | UTF-16: {u16:,} / 100,000 ({100000 - u16:+,})", flush=True)
    assert u16 < 100000, f"Over 100,000 UTF-16 limit ({u16})!"
    # Local smoke test
    exe = args.cpp.with_suffix(".exe")
    if exe.exists():
        env = os.environ.copy(); env["MPR_BUDGET"] = "26.0"; env["MPR_BUDGET1"] = "100"
        inp = "3\n4\n3000 3000\n13000 3000\n13000 7000\n3000 7000\n3000 3000 0 0 -1 1\n3000 3500 0 0 -1 1\n3000 2500 0 0 -1 1\n3000 2000 0 0 -1 1\n"
        p = subprocess.run([str(exe)], input=inp, capture_output=True, text=True, env=env, timeout=10)
        assert p.returncode == 0 and len(p.stdout.strip().splitlines()) == 2, f"Local smoke failed: rc={p.returncode} out={p.stdout!r}"
        print(f"Local smoke PASS: {p.stdout.strip().replace(chr(10), ' | ')}", flush=True)
    cg_vm_test(code, args.cpp.stem)
    if args.submit:
        cg_submit(code)
