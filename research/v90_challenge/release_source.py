"""Lossless line packing for the 100,000 UTF-16-unit game protocol."""
from collections import Counter
import itertools
import re
import string

_LEX = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b[A-Za-z_]\w*\b''', re.ASCII)


def aliases_for_submission(source):
    split=source.index("bb bY std;")
    declarations=source[:split]
    body=source[split:]
    lines=body.split("\n")
    tokens=Counter()
    code=[line for line in lines if not line.startswith("#")]
    for line in code:
        tokens.update(t for t in _LEX.findall(line) if t[0].isascii() and (t[0].isalpha() or t[0]=="_"))
    mapping={}
    for alias,word in re.findall(r"^#define (\w+) (\w+)$",declarations,re.M|re.ASCII):
        if len(alias)<len(mapping.get(word,word)):
            mapping[word]=alias
    used=set(tokens)|set(re.findall(r"\b[A-Za-z_]\w*\b",declarations,re.ASCII))
    available=("j"+suffix for suffix in string.ascii_letters+string.digits)
    longer=("j"+a+b for a,b in itertools.product(string.ascii_letters,repeat=2))
    slots=(s for s in itertools.chain(available,longer) if s not in used)
    new=[]
    for identifier,count in sorted(tokens.items(),key=lambda e:e[1]*max(0,len(e[0])-3),reverse=True):
        if identifier in mapping or len(identifier)<4 or count<4: continue
        if (len(identifier)-3)*count<=len(identifier)+14: continue
        alias=next(slots)
        mapping[identifier]=alias
        new.append(f"#define {alias} {identifier}\n")
    for i,line in enumerate(lines):
        if not line.startswith("#"):
            lines[i]=_LEX.sub(lambda m:mapping.get(m[0],m[0]),line)
    return declarations+"".join(new)+"\n".join(lines)


def compact(source, enforce=True):
    lines = []
    joinable = False
    for raw in source.split("\n"):
        line = raw.strip(" \t\r")
        if not line or line.startswith("//"):
            continue
        directive = line.startswith("#")
        if joinable and not directive and len(lines[-1]) + len(line) < 450:
            lines[-1] += line
        else:
            lines.append(line)
        joinable = not directive and "//" not in line and line.endswith((";", "{", "}"))
    result = "\n".join(lines) + "\n"
    units = len(result.encode("utf-16-le")) // 2
    if enforce and units > 100000:
        result=aliases_for_submission(result)
        units=len(result.encode("utf-16-le"))//2
    if enforce and units > 100000:
        raise ValueError(f"Source size {units} exceeds the 100000-unit limit")
    return result
