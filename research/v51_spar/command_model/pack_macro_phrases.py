"""Make a second pass over the single-character macros in an x86 candidate."""

from collections import Counter
import re

from lattice_search import TOKEN, lattice_token_separator


OBJECT_ALIAS = re.compile(r'^#define ([\u4e00-\u9fff]) (.+)$')
PREPROCESSOR_TOKENS = {'#', '##', '\\'}


def render(tokens):
    return tokens[0]+''.join(lattice_token_separator(a,b)+b for a,b in zip(tokens,tokens[1:])) if tokens else ''


def code_line(line):
    return line and len(line)<12000 and not line.lstrip().startswith('#') and '//' not in line


def inline_small_aliases(source):
    lines = source.split('\n')
    definitions = {}
    tokens, prefix = {}, {}
    protected = set()
    for i,line in enumerate(lines):
        match = OBJECT_ALIAS.fullmatch(line)
        if match:
            name, body = match.groups()
            definitions.setdefault(name,[]).append(i)
            prefix[i] = f'#define {name} '
            tokens[i] = tuple(TOKEN.findall(body))
        elif code_line(line):
            prefix[i] = ''
            tokens[i] = tuple(TOKEN.findall(line))
        else:
            protected.update(TOKEN.findall(line))
    end = max((i for indices in definitions.values() for i in indices),default=-1)
    for i,words in tokens.items():
        if i<end and not prefix[i]:
            protected.update(words)
    eligible = {name:idx[0] for name,idx in definitions.items() if len(idx)==1 and name not in protected}
    while eligible:
        count = Counter(word for words in tokens.values() for word in words if word in eligible)
        gain,name = max((len(lines[i])+1-count[name]*(len(render(tokens[i]))-1),name)
                        for name,i in eligible.items())
        if gain<=0:
            break
        index = eligible.pop(name)
        replacement = tokens[index]
        if name in replacement or PREPROCESSOR_TOKENS.intersection(replacement):
            continue
        changes = {}
        saved = len(lines[index])+1
        for i,words in tokens.items():
            if i==index or name not in words:
                continue
            expanded = tuple(token for word in words for token in (replacement if word==name else (word,)))
            line = prefix[i]+render(expanded)
            saved += len(lines[i])-len(line)
            changes[i] = (expanded,line)
        if saved>0:
            del tokens[index]
            lines[index] = None
            for i,(words,line) in changes.items():
                tokens[i],lines[i] = words,line
    return '\n'.join(line for line in lines if line is not None)


def protected_arguments(tokens, function_macros):
    protected = set()
    for i,token in enumerate(tokens[:-1]):
        if token not in function_macros or tokens[i+1]!='(':
            continue
        depth = 0
        for j in range(i+1,len(tokens)):
            depth += (tokens[j]=='(') - (tokens[j]==')')
            if depth==0:
                protected.update(range(i,j+1))
                break
    return protected


def reuse_aliases(source, function_macros):
    lines = source.split('\n')
    aliases = {}
    last = -1
    for i,line in enumerate(lines):
        match = OBJECT_ALIAS.fullmatch(line)
        if match:
            last = i
            words = tuple(TOKEN.findall(match[2]))
            if words and not PREPROCESSOR_TOKENS.intersection(words):
                aliases.setdefault(words[0],[]).append((words,match[1]))
    for i in range(last+1,len(lines)):
        if not code_line(lines[i]):
            continue
        tokens = tuple(TOKEN.findall(lines[i]))
        if not tokens:
            continue
        locked = protected_arguments(tokens,function_macros)
        # The separator cost depends on which token the next path begins with.
        paths = [[] for _ in tokens]+[[(0,'',-1,-1)]]
        for at in range(len(tokens)-1,-1,-1):
            word = tokens[at]
            choices = [(word,at+1)]
            if at not in locked:
                for phrase,glyph in aliases.get(word,()):
                    end = at+len(phrase)
                    if phrase==tokens[at:end] and not any(j in locked for j in range(at,end)):
                        choices.append((glyph,end))
            for name,end in choices:
                rest,sub = min((cost+len(lattice_token_separator(name,other) if other else ''),j)
                               for j,(cost,other,_,_) in enumerate(paths[end]))
                paths[at].append((len(name)+rest,name,end,sub))
        at,choice = 0,min(range(len(paths[0])),key=lambda j:paths[0][j][0])
        words = []
        while at<len(tokens):
            _,word,at,choice = paths[at][choice]
            words.append(word)
        packed = render(words)
        if len(packed)<len(lines[i]):
            lines[i] = packed
    return '\n'.join(lines)


def reuse_phrases(source, function_macros, limit, units):
    lines = source.split('\n')
    bodies = {i:tuple(TOKEN.findall(line)) for i,line in enumerate(lines) if code_line(line)}
    definitions = []
    used = set(source)
    remaining = units(source)-limit
    glyphs = (chr(code) for code in range(0x4e00,0xa000) if chr(code) not in used)
    for glyph in glyphs:
        if remaining<=0:
            break
        locked = {i:protected_arguments(words,function_macros) for i,words in bodies.items()}
        counts = Counter(words[at:at+n] for i,words in bodies.items() for n in range(2,6)
                         for at in range(len(words)-n+1) if not any(j in locked[i] for j in range(at,at+n)))
        scores = [((len(render(phrase))-2)*count-len(render(phrase))-11,phrase)
                  for phrase,count in counts.items() if count>=4 and not PREPROCESSOR_TOKENS.intersection(phrase)
                  and not any(t.startswith(('"',"'")) for t in phrase)]
        scores.sort(reverse=True)
        best = (0,'',{})
        for estimate,phrase in scores[:15]:
            if estimate<=0:
                break
            define = f'#define {glyph} {render(phrase)}'
            saved,changed = -len(define)-1,{}
            for i,words in bodies.items():
                next_words,at = [],0
                while at<len(words):
                    end = at+len(phrase)
                    if words[at:end]==phrase and not any(j in locked[i] for j in range(at,end)):
                        next_words.append(glyph)
                        at = end
                    else:
                        next_words.append(words[at])
                        at += 1
                if len(next_words)!=len(words):
                    saved += len(render(words))-len(render(next_words))
                    changed[i] = tuple(next_words)
            if saved>best[0]:
                best = saved,define,changed
        saved,define,changed = best
        if not saved:
            break
        remaining -= saved
        definitions.append(define)
        bodies.update(changed)
    for i,words in bodies.items():
        packed = render(words)
        if len(packed)<len(lines[i]):
            lines[i] = packed
    last_include = max(i for i,line in enumerate(lines) if line.startswith('#include '))
    index = last_include+1
    while index<len(lines) and lines[index].startswith('#endif'):
        index += 1
    lines[index:index] = definitions
    return '\n'.join(lines)
