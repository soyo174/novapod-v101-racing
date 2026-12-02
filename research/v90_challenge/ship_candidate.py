"""Build the size-checked standalone race program from the frozen source and readable changes."""
import argparse
from hashlib import sha256
from pathlib import Path
from build_candidate import HERE, TARGET, replace_once
from release_source import compact
from weight_codec import cpp_literal, encode_raw, encoded_weights, pack_text


def repack(source, original, weights=None):
    data,raw_digest=encoded_weights(original) if weights is None else encode_raw(weights)
    start=source.index('aw H char*zaA="')+len('aw H char*zaA="')
    end=source.index('";',start)
    source=source[:start]+cpp_literal(pack_text(data))+source[end:]
    source=replace_once(source,"V bq zaB=130473;","V bq zaB="+str(len(data))+";")
    start=source.index("aw de zav(")
    end=source.index("aw Y F zbs(",start)
    source=source[:start]+(HERE/"decode_weights.inc").read_text(encoding="utf-8")+"\n"+source[end:]
    start=source.index("de bP=zau(")
    end=source.index("#endif",start)
    source=source[:start]+"zbr(decodeWeights(zau(zaa::zaA,zaa::zaB)));\n"+source[end:]
    return source,raw_digest


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--policy",choices=["original","matrix","augmented","guarded","replica","halving","reply"],default="guarded")
    parser.add_argument("--kernel",choices=["original","portable","runtime"],default="original")
    args=parser.parse_args()
    raw=args.opponent.read_bytes()
    if sha256(raw).hexdigest()!=TARGET or args.opponent.resolve()==args.output.resolve():
        parser.error("Require the frozen opponent and a separate output")
    original=raw.decode().replace("\r\n","\n")
    source=original
    if args.policy=="matrix":
        from matrix_search import assemble
        source=assemble(raw)
    elif args.policy=="augmented":
        from augmented_matrix import assemble
        source=assemble(raw)
    elif args.policy=="guarded":
        from augmented_matrix import guarded
        source=guarded(raw)
    elif args.policy in ("replica","halving"):
        from search_variants import independent_prediction, paired_halving
        source=(independent_prediction if args.policy=="replica" else paired_halving)(raw)
    elif args.policy=="reply":
        from response_search import assemble
        source=assemble(raw,headroom=True)
    if args.kernel!="original":
        from exact_kernel import add_kernels
        source=add_kernels(source,portable_only=args.kernel=="portable")
    source,digest=repack(source,original)
    result=compact(source)
    args.output.write_bytes(result.encode())
    print("model",digest,"UTF-16 units",len(result.encode("utf-16-le"))//2,
          "source",sha256(result.encode()).hexdigest())
