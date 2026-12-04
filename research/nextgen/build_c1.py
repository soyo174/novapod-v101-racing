"""Build the four-view root prototype from the frozen V105.1 submission."""
import argparse
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / "versions/novapod_v105_1.cpp"
DIGEST = "b8bec45f272ac8dbc9a21446a65082e029b3a6ca8d971f50b5e6e650ef308e24"

VIEWS = """
void rootViews(const G& game, 勯::batch4::Rows& inputs, int* order) {
    static_assert(剁 == 勯::batch4::stride);
    for (int side = 0; side < 2; ++side) {
        float* view = inputs.data[2 * side];
        float* mirror = inputs.data[2 * side + 1];
        卻(game, side, view, side == 0 ? order : nullptr);
        memcpy(mirror, view, 剁 * sizeof(float));
        凯(mirror);
    }
}
"""

ROOT_EVAL = """
    勯::batch4::Rows views;
    rootViews(g, views, o);
    float preds[4][98], values[4];
    勯::batch4::evaluate(NET, views, preds, values);
    memset(l, 0, sizeof(l));
    float s = 0;
    for (int view = 0; view < 4; ++view) {
        if (view < 2) s += values[view]; else s -= values[view];
        for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b) {
            int dst = 7 * a + b;
            int src = (view & 1) ? 7 * 凝[a] + 凝[b] : dst;
            if (view < 2) {
                l[dst] += preds[view][src];
                l[49 + dst] += preds[view][49 + src];
            } else lo[dst] += preds[view][src];
        }
    }
    X.v = s * .25f;
    for (int i = 0; i < 98; ++i) l[i] *= .5f;
    for (int i = 0; i < 49; ++i) lo[i] *= .5f;
"""


def build(cross_branch=False):
    data = BASE.read_bytes()
    if sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected V105.1 source")
    source = data.decode("utf8")
    namespace = "榓 匪 沒"
    kernel = (HERE / "batch4.cpp").read_text("utf8")
    if source.count(namespace) != 1:
        raise ValueError("Missing search namespace")
    source = source.replace(namespace, "\n" + kernel + "\n" + namespace)
    start = source.index("F 劲(N&X,I d)")
    source = source[:start] + VIEWS + source[start:]
    start = source.index("櫜 l 楶 檧(l 楢", start)
    stop = source.index("}檫 d&1)", start)
    source = source[:start] + ROOT_EVAL + source[stop:]
    if cross_branch:
        phase = "楐 ok=true 槉 4 榽 椎!勐(櫴 ok 橷;椿}椎!ok)椿"
        anchor = "欟 匉(櫑 劾"
        if source.count(phase) != 1 or source.count(anchor) != 1:
            raise ValueError("Missing main search phase")
        scheduler = (HERE / "virtual_batch.cpp").read_text("utf8")
        source = source.replace(anchor, "\n" + scheduler + "\n" + anchor)
        source = source.replace(phase, "if(!virtualBatch::step())break;")
    return source


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--cross-branch", action="store_true")
    args = cli.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    data = build(args.cross_branch).encode("utf8")
    args.output.write_bytes(data)
    print(sha256(data).hexdigest(), len(data.decode().encode("utf-16-le")) // 2, "UTF-16 units")
