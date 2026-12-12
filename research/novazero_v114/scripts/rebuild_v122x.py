"""Rebuild V122x #41975804 from the immutable V120f source. Requires Python 3.10+ and g++."""

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[2]
baseline = root / "versions/novapod_v120f_41975457.cpp"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def replace(s, x, y, n=1):
    assert s.count(x) == n, (x, s.count(x), n)
    return s.replace(x, y)


def src():
    b = baseline.read_bytes()
    assert digest(b) == "04310571d1be1013b2a4204f5110ea232814313dfd901707776d6b17996f3f1c"
    return b.decode()


def lazy(s, width=160):
    # Save the normalized integer last hidden layer in an untouched node.
    s = replace(s, "冱 乓{", "冱 缓{凱 丒[" + str(width) + "];典 专;};冱 乓{")
    s = replace(s, "典*乛=冇)兵", "典*乛=冇,缓*存=冇)兵")
    s = replace(s, "丠(М 冐 乚)", "丠(М 冐 存){刭 存->丒,q.丒,凉 存->丒));存->专=q.专;}兹 乚)")
    s = replace(s, "倰 值 写[倪]兼;", "union{倰 值 写[倪];丄::缓 库;};};")
    s = replace(s, "俙(g,0,佺,侅)几 偸,&凹);", "俙(g,0,佺,侅)几 冇,&凹,&倾.库);倾 凬=倾 凇=0;倾.倸=-2;")
    s = replace(s, "兹!(偷==冬)傊(倾,偷,偸,偷?冇:傋)", "兹!偷)傊(倾,偷,偸,傋)")
    s = replace(
        s,
        "!倾 凬){剥 冼 傦=",
        "!倾 凬){剥;兹 倾.倸==-2){auto&q=倾.库;丄::乒<円,円>(俇.乔[7]刿 偸);倾.值[0][0].倳=0;}else{典 傦=",
    )
    s = replace(s, ";}}傊(倾,d,偸)", ";}}}傊(倾,d,偸)")
    s = replace(s, "偀[u].倸=凡;", "兹 偀[u].倸>=0)偀[u].倸=凡;")
    return s


def minhead(s):
    h, t = s.rsplit("\n剟 七=", 1)
    h = re.sub(r" {2,}", " ", h)
    h = re.sub(r" +$", "", h, flags=re.MULTILINE)
    h = re.sub(r"(?<=[,;=}{(*+-]) +", "", h)
    h = re.sub(r" +(?=[,;=}{)*])", "", h)
    return h + "\n剟 七=" + t


def ez(s):
    h = s.index("剟 七=0;")
    return s[:h] + re.sub(r'u"~[^"]+"', 'u"~model"', s[h:])


def check_expand(s, compact):
    def expand(s):
        cmd = ["g++", "-w", "-E", "-P", "-x", "c++", "-"]
        text = re.sub("^#(?:include|pragma).*?$", "", ez(s), flags=re.MULTILINE)
        out = subprocess.run(cmd, input=text.encode(), capture_output=True, check=True).stdout.decode()
        return re.sub(
            r"\\U([0-9a-fA-F]{8})|\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1] or m[2], 16)), out
        )

    sys.path.insert(0, str(root / "research/novazero_v114/scripts"))
    from pack_v114 import TOK_RE

    a, b = (TOK_RE.findall(expand(x)) for x in (s, compact))
    if a != b:
        n = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        raise ValueError(n, a[n - 4 : n + 5], b[n - 4 : n + 5])


def compact(s):
    # Collapse one-use object macros, taking the model out first.
    m = re.search('u"~[^"]+"', s)[0]
    a = replace(s, m, 'u"~model"')
    for key in ["刴", "剤", "八", "兮", "П"]:
        prefix = "#define " + key
        l = next((l for l in a.splitlines() if l.startswith(prefix)), None)
        if l and a.count(key) == 2:
            a = a.replace(l + "\n", "").replace(key, " " + l[len(prefix) :].strip() + " ")
    t = minhead(a)
    t = replace(t, 'u"~model"', m)
    check_expand(s, t)
    return t


def fastinn(s):
    # Inner dense layers have no partial tile for the V120f model.
    s = replace(s, "o+=З)举<4 凵 冐 o+凲<=剂)", "o+=З)举<4 凵; if 兽(丽)具;兹 o+凲<=剂)")
    return s


def prefix(s, assert_order=False):
    # Only interior nodes have sorted, contiguous PUCT visitation.
    note = "兹 !值 冝.倳&&&倾!=倿)冭;"
    if assert_order:
        note = "if(!值[t].倳&&&倾!=倿){for(int j=t+1;j<n;++j)if(值[j].倳||值[j].倱>值[t].倱)abort();break;}"
    return replace(s, "傞=t;}}具 傞;}冁 傡", "傞=t;}" + note + "}具 傞;}冁 傡")


def strict(s):
    # Start union member lifetime explicitly before writing normalized activations.
    s = replace(s, "俙(g,0,佺,侅)几", "倾.库.专=冞;俙(g,0,佺,侅)几")
    s = replace(s, "兹 偀[u].倸>=0)偀[u].倸=凡;", "偀[u].倸=凗 凡,刚.倸);")
    return s


def combine(s, check=False):
    return prefix(fastinn(strict(lazy(s))), check)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write an additional copy of the verified source")
    args = parser.parse_args()
    code = compact(combine(src())).encode()
    if digest(code) != "ba892f7537d0a291632f3e7ced2515677ff3df3e76ceb14b59512a8c2e66c708":
        raise ValueError("Submission checksum mismatch")
    if args.out:
        args.out.write_bytes(code)
    print("V122x #41975804", digest(code))
