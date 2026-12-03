"""Run marked, seat-swapped test games using the public CodinGame test API."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API='https://www.codingame.com/api/v1'


def http_failure(path, code, body, headers=None):
    try:
        detail=json.loads(body)
    except (ValueError,TypeError,UnicodeError):
        detail={}
    if not isinstance(detail,dict):
        detail={}
    error=HTTPError(API+path,int(code),str(detail.get('code',detail.get('title','API error'))),headers,None)
    error.problem=detail
    return error


def request(path, token, body=None):
    if edge:=os.environ.get('CODINGAME_EDGE'):
        # Optional per-request DNS override for the official hostname. TLS still
        # validates www.codingame.com; the bearer token only travels on stdin.
        import ipaddress
        edge=str(ipaddress.IPv4Address(edge))
        with TemporaryDirectory() as tmp:
            header_file=Path(tmp)/'headers'
            cmd=['curl','--silent','--show-error','--connect-timeout','9','--max-time','65',
                 '--resolve','www.codingame.com:443:'+edge,'--config','-','--dump-header',str(header_file),
                 '--write-out','\n%{http_code}']
            if os.name=='nt':
                cmd.append('--ssl-revoke-best-effort')
            if body is not None:
                payload=Path(tmp)/'body.json'
                payload.write_bytes(json.dumps(body,ensure_ascii=False).encode())
                cmd.extend(['-H','Content-Type: application/json; charset=utf-8','--data-binary','@'+str(payload)])
            cmd.append(API+path)
            header=f'header = "Authorization: Bearer {token}"\n'.encode()
            run=subprocess.run(cmd,input=header,capture_output=True)
            headers={}
            if header_file.exists():
                for line in header_file.read_text('latin1').splitlines():
                    name,sep,value=line.partition(':')
                    if sep and name.lower()=='retry-after':
                        headers['Retry-After']=value.strip()
        if run.returncode:
            raise URLError(f'curl transport error {run.returncode}')
        raw,code=run.stdout.rsplit(b'\n',1)
        if not 200<=int(code)<300:
            raise http_failure(path,code,raw,headers)
        return json.loads(raw)
    if os.name=='nt':
        # Use the machine's Windows proxy and certificate configuration. Carry
        # the probe and the bearer token on stdin, away from process arguments.
        script = """$ErrorActionPreference='Stop'
[Console]::InputEncoding=[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$q=[Console]::In.ReadToEnd()|ConvertFrom-Json
$params=@{UseBasicParsing=$true;Uri=$q.uri;TimeoutSec=60;Headers=@{Authorization=('Bearer '+$q.token)}}
if($q.body){$params.Method='POST';$params.ContentType='application/json; charset=utf-8';$params.Body=[Text.Encoding]::UTF8.GetBytes($q.body)}
try {$response=Invoke-WebRequest @params;[Console]::Write([Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray()))}
catch {
    $resp=$_.Exception.Response
    if($resp) {
        [Console]::Error.WriteLine([int]$resp.StatusCode)
        [Console]::Error.WriteLine($resp.Headers['Retry-After'])
        if($_.ErrorDetails.Message) {[Console]::Error.Write($_.ErrorDetails.Message)}
        else { $reader=[IO.StreamReader]::new($resp.GetResponseStream());[Console]::Error.Write($reader.ReadToEnd()) }
    }
    exit 2
}
"""
        payload=dict(uri=API+path,token=token,body=json.dumps(body,ensure_ascii=False) if body else None)
        r=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                         input=json.dumps(payload,ensure_ascii=False).encode(),capture_output=True)
        if r.returncode:
            lines=r.stderr.decode(errors='replace').splitlines()
            if lines and lines[0].isdigit():
                headers={'Retry-After':lines[1]} if len(lines)>1 and lines[1] else {}
                raise http_failure(path,lines[0],'\n'.join(lines[2:]),headers)
            raise URLError('Windows request failed')
        return json.loads(r.stdout)
    data=None if body is None else json.dumps(body,ensure_ascii=False).encode()
    req=Request(API+path,data=data,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json; charset=utf-8','User-Agent':'NovaPod research'})
    try:
        with urlopen(req,timeout=65) as response:
            return json.load(response)
    except HTTPError as error:
        raise http_failure(path,error.code,error.read(),error.headers) from error


def save(path, data):
    draft=path.with_suffix('.tmp')
    draft.write_text(json.dumps(data,separators=(',',':')),encoding='utf8')
    draft.replace(path)


def result(log, seat, seed, label='V102'):
    game=log['log']
    options=dict(line.split('=',1) for line in game['game_options'].splitlines() if '=' in line)
    if int(options['seed'])!=seed:
        raise ValueError('Unexpected platform seed')
    labels={}
    for frame in game['frames']:
        team=frame.get('agent')
        if team is not None and team not in labels and frame.get('stdout','').strip():
            words=frame['stdout'].splitlines()[0].split()
            labels[team]=words[3] if len(words)>3 else ''
    expected=['V51a','V51a']
    expected[seat]=label
    if [labels.get(i) for i in (0,1)]!=expected:
        raise ValueError(f'Platform did not run the intended two controllers: {labels}')
    scores=game['scores']
    by_timeout=[f['agent'] for f in game['frames'] if 'Timeout: the program' in f.get('referee','') and 'agent' in f]
    errors=('invalid input','invalid output','program crashed','program exited')
    program_errors=sorted({f['agent'] for f in game['frames'] if 'agent' in f
                           and any(e in f.get('referee','').lower() for e in errors)})
    row=dict(seed=seed,seat=seat,game=game['game_id'],scores=scores,
             won=scores[seat]>scores[1-seat],
             race_win=scores[seat]>scores[1-seat] and not by_timeout and not program_errors,
             program_timeouts=by_timeout,map=options['map'],roles=expected)
    if program_errors:
        row['program_errors']=program_errors
    return row


def retry_seconds(error, default):
    detail=getattr(error,'problem',{})
    for value in ((error.headers or {}).get('Retry-After'), detail.get('retry_after_seconds'),
                  detail.get('rate_limit',{}).get('resets_in_seconds')):
        try:
            return max(1,float(value))
        except (TypeError,ValueError):
            pass
    return default


def poll(token, game_id, reply, note):
    delay=3
    while reply.get('status')=='running':
        time.sleep(delay)
        try:
            reply=request(f'/test-games/{game_id}?wait=25&format=json',token)
            delay=2
        except HTTPError as error:
            if error.code not in (408,429,500,502,503,504):
                raise
            delay=retry_seconds(error,min(45,delay*2))
            note('poll-http',status=error.code,seconds=delay,game=game_id)
        except (TimeoutError,URLError):
            delay=min(45,max(3,delay*2))
            note('poll-transport',seconds=delay,game=game_id)
    return reply


def create(token, body, seed, seat, label, note, validate=None):
    path='/puzzles/mad-pod-racing/test-games?wait=0&format=json'
    delay=3
    ambiguous=False
    while True:
        try:
            return request(path,token,body)
        except HTTPError as error:
            detail=getattr(error,'problem',{})
            if error.code==409 and (detail.get('code')=='test-game-running' or detail.get('test_game_id')):
                game_id=detail.get('test_game_id')
                if ambiguous and game_id:
                    # A lost POST acknowledgement can be recovered from the
                    # account's single running ticket. Keep only a game whose
                    # frozen seed and both first-turn controller labels match.
                    reply=poll(token,game_id,{'status':'running'},note)
                    if reply.get('status')=='done':
                        try:
                            if validate is None:
                                result(reply,seat,seed,label)
                            else:
                                validate(reply)
                        except (ValueError,KeyError):
                            pass
                        else:
                            note('recovered-ticket',game=game_id)
                            return reply
                    ambiguous=False
                delay=retry_seconds(error,8)
            elif error.code in (408,429,500,502,503,504):
                ambiguous |= error.code!=429
                delay=retry_seconds(error,min(45,max(4,delay*2)))
            else:
                raise
            note('create-http',status=error.code,seconds=delay)
        except (TimeoutError,URLError):
            ambiguous=True
            delay=min(45,max(4,delay*2))
            note('create-transport',seconds=delay)
        time.sleep(delay)


def run(args):
    label=getattr(args,'label','V102')
    goal=getattr(args,'target_race_wins',None)
    total=2*args.maps
    if goal is not None and not 1<=goal<=total:
        raise ValueError('Target race wins must fit in the scheduled series')
    args.out.mkdir(parents=True,exist_ok=True)
    token=args.token.read_text(encoding='utf-8-sig').strip()
    codes=[p.read_text('utf8') for p in (args.inner,args.outer)]
    seeds=random.Random(args.panel).sample(range(1,2**31),args.maps)
    manifest=dict(seeds=seeds,sources=[sha256(c.encode()).hexdigest() for c in codes])
    manifest_path=args.out/'manifest.json'
    if manifest_path.exists() and json.loads(manifest_path.read_bytes())!=manifest:
        raise ValueError('Different source or fixture list in this directory')
    save(manifest_path,manifest)
    rows=[]
    ready=0
    for seed in seeds:
        previous_map=None
        for seat in (0,1):
            prefix=f'{seed}-{seat}'
            ticket=args.out/(prefix+'.id')
            log=args.out/(prefix+'.json')
            def note(event,**extra):
                with (args.out/'requests.jsonl').open('a',encoding='utf8') as stream:
                    print(json.dumps(dict(at=int(time.time()),seed=seed,seat=seat,event=event,**extra)),file=stream)
                print(f'{prefix} {event} {extra}',flush=True)
            while not log.exists():
                if not ticket.exists():
                    if ready>time.monotonic():
                        wait=max(0,ready-time.monotonic())
                        note('quota-wait',seconds=round(wait,1))
                        time.sleep(wait)
                    body=dict(language='C++',code=codes[seat],opponents=['me'],game_options=f'seed={seed}',
                              show_in_ide=False,overwrite_ide_code=False,overwrite_ide_game_parameters=False)
                    reply=create(token,body,seed,seat,label,note)
                    game_id=reply['test_game_id']
                    save(ticket,game_id)
                    limit=reply.get('limits',{}).get('test_games',{})
                    if limit.get('remaining')==0:
                        ready=time.monotonic()+max(1,limit.get('resets_in_seconds',1))
                else:
                    game_id=int(ticket.read_text())
                    reply={'status':'running'}
                reply=poll(token,game_id,reply,note)
                if reply['status']!='done':
                    failure=str(reply.get('failure','')).lower()
                    if 'code machine' in failure and ('busy' in failure or 'available' in failure):
                        save(args.out/f'{prefix}-failed-{game_id}.json',reply)
                        ticket.unlink()
                        note('machine-unavailable',game=game_id,seconds=90)
                        time.sleep(90)
                        continue
                    raise RuntimeError(f'Platform test {game_id} {reply.get("status")}: {reply.get("failure")}')
                try:
                    result(reply,seat,seed,label)
                except (KeyError,ValueError):
                    save(args.out/f'{prefix}-unverified-{game_id}.json',reply)
                    raise
                save(log,reply)
            row=result(json.loads(log.read_bytes()),seat,seed,label)
            if previous_map is not None and row['map']!=previous_map:
                raise ValueError('Map changed while swapping the two controllers')
            previous_map=row['map']
            rows.append(row)
            save(args.out/'scores.json',rows)
            wins=sum(r['race_win'] for r in rows)
            print(f'{len(rows)}/{total} {wins} race wins; game {row["game"]}',flush=True)
            if goal is not None and wins+total-len(rows)<goal:
                print(f'Stopped with at most {wins+total-len(rows)}/{total} genuine wins possible',flush=True)
                return


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    for name in ('inner','outer','out','token'):
        ap.add_argument(name,type=Path)
    ap.add_argument('--maps',type=int,default=12)
    ap.add_argument('--panel',default='novapod-platform-response-v1')
    ap.add_argument('--label',default='V102',help='Candidate marker printed on its first move')
    ap.add_argument('--target-race-wins',type=int,help='Stop creating games once this target becomes impossible')
    run(ap.parse_args())
