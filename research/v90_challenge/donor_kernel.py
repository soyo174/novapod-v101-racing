"""Copy the functional V100 int8 network, keeping the host encoder, action search and model container."""
from collections import defaultdict
import functools
import re
import subprocess

TOKEN = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|0[xX][0-9a-fA-F]+[uUlL]*|(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?[uUlLfF]*|[A-Za-z_]\w*|>>=|<<=|\.\.\.|::|->|\+\+|--|<<|>>|&&|\|\||[+\-*/%^&|!=<>]=|[^\s]''', re.ASCII)


@functools.lru_cache(maxsize=65536)
def separator(left, right, token_pattern=TOKEN):
    if (left[-1].isalnum() or left[-1]=='_') and (right[0].isalnum() or right[0]=='_'):
        return ' '
    return ' ' if token_pattern.findall(left+right) != [left,right] else ''


def pack_model(code, headers):
    aliases = {name:TOKEN.findall(value) for name,value in re.findall(r'^#define (\w+) ([^\n]+)$',headers,re.M|re.ASCII)}
    @functools.lru_cache(None)
    def expanded(token):
        if token not in aliases: return (token,)
        return tuple(s for t in aliases[token] for s in expanded(t))
    patterns = defaultdict(list)
    for name in aliases:
        tokens = expanded(name)
        if tokens and len(''.join(tokens)) > len(name): patterns[tokens[0]].append((tokens,name))
    for options in patterns.values(): options.sort(key=lambda x:(-len(x[0]),len(x[1]),x[1]))
    rename = {'ZD':'zaD','Zc':'zac','Z7':'zbg','Z9':'zbi','Qa':'zbj','QO':'224','QP':'128'}
    tokens = [rename.get(t, 'nativeLocal'+t if t in aliases else t) for t in TOKEN.findall(code)]
    output=[]; pos=0; prev=''; length=0
    while pos<len(tokens):
        t=tokens[pos]; used=1
        for sequence, name in patterns.get(t,()):
            if tuple(tokens[pos:pos+len(sequence)])==sequence:
                t=name;used=len(sequence);break
        if prev: output.append(separator(prev,t))
        output.append(t);length+=len(t);prev=t;pos+=used
        if length>=260 and t in (';', '}', '{'):
            output.append('\n'); prev='';length=0
    return ''.join(output)


def native_network(host, donor, compiler):
    lines=donor.decode('utf8').replace('\r\n','\n').split('\n')
    source='\n'.join(line.split('"',1)[0]+'"";' if len(line)>16000 else line
                     for line in lines if not line.startswith('#include '))
    preprocessed=subprocess.run([str(compiler),'-E','-P','-std=c++17','-DNDEBUG','-x','c++','-'],
                                input=source.encode(),capture_output=True,check=True).stdout.decode()
    model=preprocessed[preprocessed.index('struct ZD{'):preprocessed.index('struct Zx{')]
    model=model[:model.index('static vector<U8> Zu(')]+'\nMODELLOADER\n'+model[model.index('static inline F Qj('):]
    model=model[:model.index('void init(){')]+ '\nvoid init(){Qi(decodeWeights(zau(zaa::zaA,zaa::zaB)));}\n'+ model[model.index('static inline F Qk('):]
    start=host.index('aW zaD{');end=host.index('aW zax{',start)
    loader=host[host.index('aw de zau(',start):host.index('aw Y F zbs(',start)]
    model=pack_model(model,host[:host.index('bb bY std;')]).replace('MODELLOADER','\n'+loader+'\n')
    return host[:start]+model+'\n'+host[end:]
