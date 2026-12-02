"""Losslessly encode V90 weights by their quantization width and float byte plane."""
from collections import Counter
from hashlib import sha256
import struct
import re
import unicodedata

ALPHABET = "".join(chr(i) for i in range(1,65536) if i not in (10,13,34,92) and not 0xd800 <= i <= 0xdfff)
RADIX = len(ALPHABET)
SCALE = 4096
LOW = 1 << 23


def unpack_text(text, length):
    lookup = {c:i for i,c in enumerate(ALPHABET)}
    raw = bytearray()
    for pos in range(0,len(text),129):
        value = 0
        for char in reversed(text[pos:pos+129]):
            value = value*RADIX+lookup[char]
        raw.extend(value.to_bytes(256,"little"))
    return raw[:length]


def pack_text(raw):
    chars = []
    for pos in range(0,len(raw),256):
        value = int.from_bytes(raw[pos:pos+256],"little")
        for _ in range(129):
            value,digit = divmod(value,RADIX)
            chars.append(ALPHABET[digit])
        assert value == 0
    return "".join(chars)


def original_weights(source):
    containers = [('aw H char*zaA="', 'V bq zaB='), ('av H char*ZA="', 'V ba ZB=')]
    matches = [(literal, size) for literal, size in containers if source.count(literal) == 1]
    if len(matches) != 1: raise ValueError('Unknown model container')
    anchor, size_anchor = matches[0]
    literal = source.split(anchor,1)[1].split('";',1)[0]
    literal = re.sub(r'\\(?:u([0-9a-fA-F]{4})|([0-7]{3}))',
                     lambda m: chr(int(m[1],16) if m[1] else int(m[2],8)), literal)
    size = int(source.split(size_anchor,1)[1].split(";",1)[0])
    stream = unpack_text(literal,size)
    if stream[0] == 0: return bytes(stream[1:])
    assert stream[0] == 1
    count = int.from_bytes(stream[1:5],"little")
    table = {}
    code = previous = 0
    for length,symbol in sorted((n,s) for s,n in enumerate(stream[5:261]) if n):
        code <<= length-previous
        table[length,code] = symbol
        code += 1
        previous = length
    raw = bytearray()
    length = code = 0
    for byte in stream[261:]:
        for shift in range(7,-1,-1):
            code = code*2+((byte>>shift)&1)
            length += 1
            if (length,code) in table:
                raw.append(table[length,code])
                if len(raw) == count: return bytes(raw)
                code = length = 0
    raise ValueError("Incomplete original weight stream")


def cpp_literal(text):
    def safe(c):
        code=ord(c)
        if code<32 or code==127:
            return "\\"+format(code,"03o")
        if code in (0x85,0x2028,0x2029) or unicodedata.category(c)=="Cf":
            return "\\u"+format(code,"04x")
        return c
    return "".join(map(safe,text))


def fields():
    def floats(count):
        for _ in range(count): yield from ((0,1),(1,1),(2,1),(3,1))
    def matrix(count,group):
        for start in range(0,count,32):
            yield from ((4,1),(5,1),(group,min(32,count-start)))
    yield from floats(208*2)
    yield from matrix(160*208,7)
    yield from floats(160)
    for _ in range(2):
        for rows,cols in [(104,160),(104,160),(160,104)]:
            yield from matrix(rows*cols,6)
            yield from floats(rows)
    yield from matrix(32*160,6)
    yield from floats(32*2+2)
    yield from matrix(32*160,7)
    yield from floats(32)


def group_weights(raw):
    groups=[bytearray() for _ in range(8)]
    pos=0
    for group,size in fields():
        groups[group].extend(raw[pos:pos+size])
        pos+=size
    if pos != len(raw): raise ValueError("Network layout length mismatch")
    return groups


def encode_group(group):
    counts=Counter(group)
    span=max(counts)+1
    freq=[max(1,round(counts[s]*SCALE/len(group))) if counts[s] else 0 for s in range(span)]
    delta=SCALE-sum(freq)
    while delta:
        step=1 if delta>0 else -1
        candidates=[s for s in counts if step>0 or freq[s]>1]
        symbol=max(candidates,key=lambda s:step*(counts[s]*SCALE/len(group)-freq[s]))
        freq[symbol]+=step
        delta-=step
    starts=[]
    total=0
    for f in freq:
        starts.append(total)
        total+=f
    x=LOW
    emitted=bytearray()
    for s in reversed(group):
        f=freq[s]
        threshold=((LOW//SCALE)<<8)*f
        while x>=threshold:
            emitted.append(x&255)
            x>>=8
        x=(x//f)*SCALE+x%f+starts[s]
    data=struct.pack("<IH",len(group),span)+struct.pack("<"+"H"*span,*freq)+struct.pack("<I",x)+bytes(reversed(emitted))
    plain=struct.pack("<IH",len(group),0)+group
    return data if len(data)<len(plain) else plain


def decode_groups(data):
    groups=[]
    pos=0
    for _ in range(8):
        length,span=struct.unpack_from("<IH",data,pos)
        pos+=6
        if not span:
            groups.append(data[pos:pos+length])
            pos+=length
            continue
        freq=struct.unpack_from("<"+"H"*span,data,pos)
        pos+=2*span
        x=struct.unpack_from("<I",data,pos)[0]
        pos+=4
        starts=[]
        table=[]
        for s,f in enumerate(freq):
            starts.append(len(table))
            table.extend([s]*f)
        group=bytearray()
        for _ in range(length):
            k=x%SCALE
            s=table[k]
            group.append(s)
            x=freq[s]*(x//SCALE)+k-starts[s]
            while x<LOW:
                x=x*256+data[pos]
                pos+=1
        if x!=LOW: raise ValueError("rANS terminal state mismatch")
        groups.append(group)
    if pos!=len(data): raise ValueError("Bytes left after decoding network")
    return groups


def encoded_weights(source):
    return encode_raw(original_weights(source))


def encode_raw(raw):
    groups=group_weights(raw)
    data=b"".join(encode_group(group) for group in groups)
    check=decode_groups(data)
    assert check==groups
    rebuilt=bytearray()
    cursor=[0]*8
    for group,n in fields():
        rebuilt.extend(check[group][cursor[group]:cursor[group]+n])
        cursor[group]+=n
    assert rebuilt==raw
    return data,sha256(raw).hexdigest()
