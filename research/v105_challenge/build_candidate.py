"""Generate a candidate from the LF-normalized source of CodinGame submission 41886440."""
import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'versions/novapod_v105_0.cpp'
PIN = '018170a5e4ce640cc6e87a39ce57cbffb3a478d4483cc558bc014c5b8490ebf1'


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Unexpected source marker: {old}')
    return text.replace(old, new, 1)


def rescue(source):
    # Only the emergency branch uses this obsolete 65-element policy buffer.
    source = once(source, 'l[65],协', 'l[98],协')
    source = once(source, '楜 劤 榴(櫑 g)', 'I J[2][2];楜 劤 榴(櫑 g)')
    start = source.index('勖 汼 o,刴 椢;楜 劀')
    end = source.index('槌<(3)櫭', start)
    # This replaces the end of the network callback plus the entire old per-pod
    # chooser. J holds encoded joint actions, using the normal tree's 7-to-8 map.
    # Own legality masks are seven-wide in policy order. Opponent masks are in
    # native eight-action order. Each side's 49 logits are already in policy order.
    selection = (
        '勖(g,o,刴);'
        'for(I e=0;e<2;++e){I a=-1,b=-1;const F*v=l+49*e;'
        'for(I z=0;z<49;++z){I i=z/7,j=z%7;'
        'if(!刴[e][0][e?凟[i]:i]||!刴[e][1][e?凟[j]:j])continue;'
        'if(a<0||v[z]>v[a]){b=a;a=z;}else if(b<0||v[z]>v[b])b=z;}'
        'if(a<0)a=8;if(b<0)b=a;'
        'J[e][0]=劬(7,a/7,a%7);J[e][1]=劬(7,b/7,b%7);}};'
    )
    source = source[:start] + selection + source[end:]
    start = source.index('r=劀(1,0),y=劀(1,1)')
    end = source.index('M 勦', start)
    source = source[:start] + '劂=J[1][s==1];' + source[end:]
    source = once(source, '劀(0,劵)', '(劵?J[0][0]&7:J[0][0]>>3)')
    return once(source, '劀(1,0)*8+劀(1,1)', 'J[1][0]')


def finish_second_reply(source):
    # Only candidates with comparable two-reply scores can enter the reranked pool.
    source = once(source, '樌){椒<樒&&毐<樋 榽', '樌){I i=0;for(;i<樒&&毐<樋;++i)')
    return once(source, '0.28f*v1;}江 樭,樭+樒', '0.28f*v1;}樒=i;江 樭,樭+樒')


def bp4_shield_cover(source):
    # Preserve top-2 actions and cover both shield-eligible pods across slots 2..3
    # without overwriting the other pod's sole shield action or duplicating slots.
    old = (
        '椂 r 椏 r<2;r 椗 氿 沁[5]欯 氣||榆 o[歼+r]]殹>0 櫴 '
        '楜 h 榴(I u 樿(r?u&7:u>>3)==6 橞 '
        '椎!(h(a 椔)|h(a 椘)|h(a 椡)|h(a 榔 樗{'
        'F bv=NEG;I ba 橭;榚<7 歆 氿[1-r]橶){'
        'F v=r?泃 q+5]:l[35+q];椎 v>bv){bv=v;ba=r?劬(7 歓 5):劬(7,5,q 椢}'
        '椎 ba 檦{a 榔=ba;s 榔=bv 榠}'
    )
    new = (
        '楜 H=[](I r,I u 樿(r?u&7:u>>3)==6 橞 '
        '椂 r 椏 r<2;r 椗 氿 沁[5]){'
        'I z=1-r,cr=0,cz=0;for(I u:a)cr+=H(r,u),cz+=H(z,u);'
        '椎!cr){F bv=NEG;I ba 橭;'
        '榚<7 歆 氿[z]橶){'
        'F v=l[r?7*q+5:35+q];椎 v>bv)bv=v,ba=劬(7,r?q:5,r?5:q);}'
        '椎 ba 檦{I k=m[z][5]&&H(z,a 榔)&&cz==1&&!H(z,ba)?2:3;'
        'a[k]=ba;s[k]=bv;'
        '椎 s 榔>沈||(s 榔==沈&&a 榔<a 椡))swap(a 椡,a 榔),swap(沈,s 榔);}}}'
    )
    return once(source, old, new)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--rescue-only', action='store_true')
    parser.add_argument('--bp4-shield', action='store_true')
    args = parser.parse_args()
    original = BASE.read_text(encoding='utf8')
    if hashlib.sha256(original.encode()).hexdigest() != PIN:
        parser.error('The baseline differs from submission 41886440.')
    candidate = rescue(original)
    if not args.rescue_only:
        candidate = finish_second_reply(candidate)
    if args.bp4_shield:
        candidate = bp4_shield_cover(candidate)
    units = len(candidate.encode('utf-16-le')) // 2
    if units > 100000:
        parser.error(f'Candidate exceeds the submission limit: {units}')
    if args.output.exists():
        parser.error('Choose a new output filename.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(candidate.encode('utf8'))
    print(args.output.name, units, hashlib.sha256(candidate.encode()).hexdigest())


if __name__ == '__main__':
    main()
