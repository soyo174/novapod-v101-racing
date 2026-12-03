"""Assemble the continuous-control candidate from the frozen sparring source."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import string
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from arena_probe import WORD, shorten
from candidate import SPAR
from timing import TOKEN, pack_lines, single


def compact_private(source, private_symbols):
    existing=set(WORD.findall(source))
    slots=(a+b for a in string.ascii_letters for b in string.ascii_letters+string.digits)
    slots=(name for name in slots if name not in existing and name not in ('if','or','do'))
    private=set(re.findall(r'\bz[a-zA-Z][a-zA-Z]\b',source,re.ASCII))
    private.update('''
        stp pod scd total Pod turn done thr Game winner step thrust disc laps
        py_sq deg ncoll dvx dvy tdv DRAW finish dc_raw or0 r1d r2d b2i mpr
        MAX_COLL MAX_TURNS OBS_DIM_V5 ETA_OBS_IDX_V5 pass_t MAXCP
        wideMoves RootPair widenRoot choseWide forcedCol forward qub bounce
    '''.split())
    mapping={name:next(slots) for name in sorted(private) if name in existing and len(name)>2}
    private_symbols.update(mapping.values())
    source=WORD.sub(lambda m:mapping.get(m.group(),m.group()),source)
    # These ordinary names may also be standard-library members elsewhere.
    # Their declarations and uses here are private to the new controller.
    loc='''baseline old world moves anchor replies certain strongest samples count
        seen side root closeMove cosine tolerance position velocity gate exit
        foe axis put add angle aim thrust direction race predictedFoe block
        camp delta power enemy command center heading anchors present quality
        proposals total top used pair value reply depth all sum weight ply order
        orientation mask logits team head best test idx compare top shortlist
        tested added width base before visits act avg conditional child branch
        pass similar rescueAction hint value theirs own match budget more other
        primary alternate prior clear slot row left right score limit shield
        predicted role main strongest p index left right angle certain
    '''.split()
    # Track global fields, constants and library names above separately.
    for name in ('thrust','total','p','shield','main'):
        loc=[x for x in loc if x!=name]
    part=source.index('struct '+mapping['RootPair'])
    end=source.index('\n}\n#ifndef SB_NO_MAIN',part)
    aliases={name:next(slots) for name in sorted(set(loc)) if len(name)>2}
    private_symbols.update(aliases.values())
    aliases.update(dict(int='I',float='F',double='D',bool='B',const='C',auto='J',
                        **{'return':'R','break':'BK','continue':'CT'}))
    return source[:part]+WORD.sub(lambda m:aliases.get(m.group(),m.group()),source[part:end])+source[end:]


def pack_submission(source):
    private_symbols=set()
    compact=pack_lines(compact_private(shorten(source),private_symbols))
    # All two-character names in this source are private C++ symbols or
    # private macros, apart from C++ keywords. Model literals and includes
    # are scanned as lexical tokens and never rewritten inside a string.
    private_symbols.update(t for t in TOKEN.findall(compact)
                           if re.fullmatch(r'[A-Za-z][A-Za-z0-9]',t)
                           and t not in ('if','do','or'))
    ideographs={name:chr(0x4E00+i) for i,name in enumerate(sorted(private_symbols))}
    packed=TOKEN.sub(lambda m:ideographs.get(m.group(),m.group()),compact)
    return packed,compact,ideographs


def build(original, trace=False, pack=True, share=.46):
    if sha256(original).hexdigest()!=SPAR:
        raise ValueError('Expected the original V51a sparring source')
    code=original.decode().replace('\r\n','\n')
    code=single(code,'KM=T.a+6','KM=T.a+12')
    code=single(code,'void da(C G&g,','M wideMoves[12][2];bool choseWide;\nvoid da(C G&g,')
    code=single(code,'I t,I a,M*m){Z2','I t,I a,M*m){if(t==1&&a>=64){m[0]=wideMoves[a-64][0];m[1]=wideMoves[a-64][1];return;}Z2')
    code=single(code,'I a0,I a1){g=g0;','I a0,I a1){g=g0;if(a1>=64){M moves[4];da(g0,o,0,a0,moves);da(g0,o,1,a1,moves+2);return g.step(moves);}')
    code=single(code,'B it(){','B it(int forcedRow=-1,int forcedCol=-1){')
    code=single(code,'i=pk(X,0,q),j=pk(X,1,q)','i=(!d&&forcedRow>=0)?forcedRow:pk(X,0,q),j=(!d&&forcedCol>=0)?forcedCol:pk(X,1,q)')
    helpers=(HERE.parent/'response.inc').read_text('utf8')
    helpers=helpers.replace('PREDICT_SHARE',str(share)).replace('EXTEND_ROOT','')
    helpers=single(helpers,'int rescueAction,','choseWide=false;\n    int rescueAction,')
    helpers=single(helpers,'while (ms()<budget*','while (UN<CN*.57 && ms()<budget*')
    helpers=single(helpers,'    for (int block=0;', '''    widenRoot(primary,alternate,other,clear,prior);
    for (int block=0;''')
    helpers=single(helpers,'    LV=-PL->v;','''    choseWide=PL->c[1][best].a>=64;
    LV=-PL->v;''')
    if trace:
        helpers=single(helpers,'    LV=-PL->v;','''    int wideN=0, wideVisits=0, kids=0;
    for(int j=0;j<PL->k[1];++j) if(PL->c[1][j].a>=64){
        ++wideN;wideVisits+=PL->c[1][j].N;
        for(int i=0;i<PL->k[0];++i) kids+=KD[PL->id+i*PL->k[1]+j]>0;
    }
    fprintf(stderr,"wide %d %d %d %d %d %d %.3f\\n",turn,wideN,wideVisits,kids,choseWide,PL->k[1],ms());
    LV=-PL->v;''')
    helpers=(HERE/'root.inc').read_text('utf8')+'\n'+helpers
    start=code.index('D bud(I n){')
    code=code[:start]+'\n'+helpers+'\n}\n'+code[code.index('#ifndef SB_NO_MAIN', start):]
    start=code.index('sy(n);I a=0,')
    code=code[:start]+'sy(n);M m[2],e[2];counterSearch(n,m,e);if(!choseWide)po(CU,m,e);PM[0]=m[0];PM[1]=m[1];'+code[code.index('Z2{J&q=m[k];', start):]
    code=code[:code.index('if(!SB_QUIET)fprintf')]+'}}\n#endif\n'
    code='\n'.join(l for l in code.split('\n') if not l.strip().startswith('//'))
    if not pack:
        return code
    return pack_submission(code)[0]


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('opponent',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--trace',action='store_true')
    p.add_argument('--expanded',action='store_true')
    p.add_argument('--share',type=float,default=.46)
    a=p.parse_args()
    dst=a.output.resolve()
    if dst==a.opponent.resolve():
        p.error('Choose a separate output')
    source=build(a.opponent.read_bytes(),a.trace,not a.expanded,a.share)
    size=len(source.encode('utf-16-le'))//2
    if not a.expanded and size>100000:
        p.error(f'Source length {size} exceeds the limit')
    dst.write_bytes(source.encode())
    print(size,sha256(dst.read_bytes()).hexdigest(),dst.name)
