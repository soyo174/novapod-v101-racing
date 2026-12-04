"""Compress a generated x86 candidate and verify its GCC translation tokens."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from lattice_search import TOKEN, model_literal, pack_candidate
from pack_macro_phrases import inline_small_aliases, reuse_aliases, reuse_phrases


LIMIT = 100000
CPP_KEYWORDS = set('''alignas alignof and and_eq asm auto bitand bitor bool break case catch
char char8_t char16_t char32_t class compl concept const consteval constexpr constinit const_cast
continue co_await co_return co_yield decltype default delete do double dynamic_cast else enum
explicit export extern false float for friend goto if inline int long mutable namespace new
noexcept not not_eq nullptr operator or or_eq private protected public register reinterpret_cast
requires return short signed sizeof static static_assert static_cast struct switch template this
thread_local throw true try typedef typeid typename union unsigned using virtual void volatile
wchar_t while xor xor_eq final override main'''.split())
UNICODE_OR_STRING = re.compile(r'''("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\\U[0-9a-fA-F]{8}|\\u[0-9a-fA-F]{4})''')
ALIAS = re.compile(r'^#define ([\u4e00-\u9fff]) ([A-Za-z][A-Za-z_0-9]+)$')
IDENTIFIER = re.compile(r'[A-Za-z][A-Za-z_0-9]{2,}')
SHORT_IDENTIFIER = re.compile(r'(?:[A-Za-z][A-Za-z_0-9]|_[a-z][A-Za-z_0-9]*)')


def size(source):
    return len(source.encode('utf-16-le'))//2


def preprocessed(compiler, path, source):
    path.write_bytes(source.encode('utf8'))
    output = subprocess.check_output([compiler, '-std=gnu++17', '-E', '-P', '-fmax-errors=4',
                                      '-fno-diagnostics-show-caret', path]).decode('utf8')
    # GCC 15 sometimes spells the same identifier using a universal character name.
    output = UNICODE_OR_STRING.sub(lambda m: chr(int(m[0][2:], 16)) if m[0].startswith('\\') else m[0], output)
    return TOKEN.findall(output)


def compiler_attributes(tokens):
    names = set()
    for i,token in enumerate(tokens):
        if token not in ('__attribute__','__attribute','__declspec') or tokens[i+1:i+2] != ['(']:
            continue
        depth = 1
        for j in range(i+2,len(tokens)):
            argument = tokens[j]
            names.add(argument)
            depth += (argument=='(') - (argument==')')
            if depth==0:
                break
    return names


def compact_names(source, packed, compiler, path):
    lines = source.split('\n')
    after = max(i for i, line in enumerate(lines) if line.startswith('#include '))+1
    marker = 'novapod_pack_header_boundary'
    if marker in source:
        raise ValueError('The header probe marker is already in use')
    lines.insert(after, 'int '+marker+';')
    probe = preprocessed(compiler, path, '\n'.join(lines))
    header_names = set(probe[:probe.index(marker)])
    macros = set(re.findall(r'(?m)^\s*#define\s+([^\s(]+)',source))
    defined = subprocess.check_output([compiler, '-std=gnu++17', '-E', '-dM', path]).decode('utf8')
    header_macros = set(re.findall(r'(?m)^#define ([A-Za-z_][A-Za-z_0-9]*)',defined))
    protected = macros | header_macros | CPP_KEYWORDS | header_names | compiler_attributes(probe)

    lines = packed.split('\n')
    for line in lines:
        directive = re.match(r'^#\s*(\w+)',line)
        if directive:
            protected.add(directive[1])
        if line.startswith(('#if','#elif','#undef','#pragma')):
            protected.update(TOKEN.findall(line))
    eligible = {}
    for line in lines:
        match = ALIAS.fullmatch(line)
        if match:
            glyph, word = match.groups()
            if glyph not in macros and word not in protected and not word.startswith('NN_'):
                eligible[word] = glyph, line
    renamed, dropped = {}, set()

    def render():
        return '\n'.join(TOKEN.sub(lambda m: renamed.get(m[0],m[0]), line)
                         if not line.startswith(('#include','#pragma')) else line
                         for line in lines if line not in dropped)

    candidate = packed
    for word, (glyph, line) in sorted(eligible.items(), key=lambda item: (-len(item[1][1]),item[0])):
        renamed[word] = glyph
        dropped.add(line)
        candidate = render()
        if size(candidate) <= LIMIT:
            return candidate, renamed

    # Some private identifiers save space only when renamed directly, since
    # their uses are too few to pay for a separate macro definition.
    counts = Counter(token for line in candidate.splitlines() if not line.startswith(('#include','#pragma'))
                     for token in TOKEN.findall(line))
    savings = sorted((bool(IDENTIFIER.fullmatch(word)),(len(word)-1)*count,word)
                     for word,count in counts.items() if word not in protected and not word.startswith('NN_')
                     and (IDENTIFIER.fullmatch(word) or SHORT_IDENTIFIER.fullmatch(word)))
    used = set(source+packed) | set(probe)
    unused = (chr(code) for code in range(0x4e00,0xa000) if chr(code) not in used)
    excess = size(candidate)-LIMIT
    for (_,saved,word),glyph in zip(reversed(savings),unused):
        renamed[word] = glyph
        excess -= saved
        if excess <= 0:
            candidate = render()
            if size(candidate) <= LIMIT:
                return candidate, renamed
    function_macros = set(re.findall(r'(?m)^#define (\w+)\(',defined))
    candidate = inline_small_aliases(render())
    if size(candidate)>LIMIT:
        candidate = reuse_aliases(candidate,function_macros)
    if size(candidate)>LIMIT:
        candidate = reuse_phrases(candidate,function_macros,LIMIT,size)
    if size(candidate)<=LIMIT:
        return candidate, renamed
    raise ValueError('The packed candidate still exceeds the submission limit')


def pack(source, compiler):
    packed = pack_candidate(source)
    standard_units = size(packed)
    renamed = {}
    with TemporaryDirectory() as folder:
        scratch = Path(folder)/'candidate.cpp'
        if standard_units > LIMIT:
            packed, renamed = compact_names(source, packed, compiler, scratch)
        canonical = [renamed.get(token,token) for token in preprocessed(compiler, scratch, source)]
        if preprocessed(compiler, scratch, packed) != canonical or model_literal(source) != model_literal(packed):
            raise ValueError('Packing changed GCC tokens or the frozen weight literal')
        subprocess.run([compiler, '-std=gnu++17', '-fsyntax-only', '-Werror=attributes',
                        '-fmax-errors=4', '-fno-diagnostics-show-caret', scratch], check=True)
    digest = lambda data: sha256(data.encode('utf8')).hexdigest()
    return packed, dict(source_sha256=digest(source), packed_sha256=digest(packed),
                        preprocessed_sha256=digest('\0'.join(canonical)), tokens=len(canonical),
                        raw_pack_units=standard_units, final_pack_units=size(packed), private_names=renamed,
                        weights_sha256=digest(model_literal(source)))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', type=Path)
    cli.add_argument('output', type=Path)
    cli.add_argument('--compiler', default='g++')
    cli.add_argument('--evidence', type=Path)
    args = cli.parse_args()
    if args.output.resolve() == args.source.resolve():
        cli.error('The packed output needs a separate path')
    packed, evidence = pack(args.source.read_bytes().decode('utf8'),args.compiler)
    args.output.write_bytes(packed.encode('utf8'))
    if args.evidence:
        args.evidence.write_text(json.dumps(evidence,indent=2)+'\n','utf8')
    print(evidence['packed_sha256'], evidence['final_pack_units'], evidence['tokens'])
