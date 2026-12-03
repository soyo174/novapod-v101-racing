"""Verify submission length, model bytes and identifier packing against GCC."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

from build import TOKEN, build, pack_submission


def preprocess(source, compiler):
    # Header declarations are identical inputs. Isolate the controller and its
    # own macros, including the token-pasting wrappers for Intel intrinsics.
    source=re.sub(r'^#include[^\n]*$', '', source, flags=re.M)
    env=os.environ.copy()
    env['PATH']=str(compiler.parent)+os.pathsep+env['PATH']
    cmd=[str(compiler),'-E','-P','-std=c++17','-x','c++','-']
    out=subprocess.run(cmd,input=source.encode(),capture_output=True,env=env,check=True)
    return out.stdout.decode('utf8').replace('\r\n','\n')


def audit(opponent, submission, compiler):
    original=opponent.read_bytes()
    expanded=build(original,pack=False)
    packed, compact, names=pack_submission(expanded)
    if submission.read_bytes()!=packed.encode('utf8'):
        raise ValueError('Submitted bytes differ from the reproducible build')
    model=re.compile(r'"~[^"]+"')
    learned=model.search(original.decode('utf8')).group()
    if model.search(packed).group()!=learned:
        raise ValueError('Packed model literal changed')
    raw_tokens,dense_tokens=TOKEN.findall(expanded),TOKEN.findall(compact)
    if len(raw_tokens)!=len(dense_tokens):
        raise ValueError('Readable controller token count changed')
    renamings={}
    for a,b in zip(raw_tokens,dense_tokens):
        if a==b:
            continue
        if not all(re.fullmatch(r'[A-Za-z_]\w*',x,re.ASCII) for x in (a,b)):
            raise ValueError(f'A nonidentifier token changed: {a!r} -> {b!r}')
        if renamings.setdefault(b,a)!=a:
            raise ValueError(f'Conflicting rename to {b}')
    reference=preprocess(compact,compiler)
    actual=preprocess(packed,compiler)
    reverse={v:k for k,v in names.items()}
    # GCC may emit raw UTF-8 or a universal character name for a non-ASCII
    # identifier. The model literal is opaque to the C++ lexer in both cases.
    term=re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|\\[uU]([0-9A-Fa-f]{8}|[0-9A-Fa-f]{4})|[\u4e00-\u9fff]')
    def restore(m):
        s=m.group()
        return reverse.get(chr(int(m[1],16)) if m[1] else s,s)
    actual=term.sub(restore,actual)
    expected=TOKEN.findall(reference)
    tokens=TOKEN.findall(actual)
    if tokens!=expected:
        i=next((i for i,(a,b) in enumerate(zip(tokens,expected)) if a!=b),min(len(tokens),len(expected)))
        raise ValueError(f'GCC tokens diverged at {i}: {tokens[i:i+5]} != {expected[i:i+5]}')
    return dict(source_sha256=sha256(packed.encode()).hexdigest(),
                utf16_units=len(packed.encode('utf-16-le'))//2,
                model_literal_sha256=sha256(learned.encode()).hexdigest(),
                readable_tokens=len(raw_tokens), preprocessed_tokens=len(tokens),
                reversible_identifiers=len(names))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('opponent','submission','compiler','report'):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    result=audit(a.opponent,a.submission,a.compiler.resolve())
    a.report.write_text(json.dumps(result,indent=2)+'\n','utf8')
    print(json.dumps(result))
