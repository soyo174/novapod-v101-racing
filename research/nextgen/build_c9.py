"""C9-A prototype: credit a joint first action if either pod can reset the team timer."""
import argparse
from hashlib import sha256
from pathlib import Path

from build_c1 import BASE, DIGEST

SELECT = """
int teamAction = -1, teamCoverage = 創[m];
float teamWorst = -1e9f;
if (teamCoverage > 0 && teamCoverage < 3) for (int action = 0; action < 64; ++action) {
    int coverage = 0;
    float worst = 1e9f;
    for (int reply = 0; reply < 3; ++reply) {
        float best = -1e9f;
        for (int pod = 0; pod < 2; ++pod)
            if (剓[pod][action][reply]) best = max(best, 剝[pod][action][reply]);
        if (best > -1e9f) {
            ++coverage;
            worst = min(worst, best);
        }
    }
    if (coverage > 創[m] &&
        (coverage > teamCoverage || (coverage == teamCoverage && worst > teamWorst))) {
        teamAction = action;
        teamCoverage = coverage;
        teamWorst = worst;
    }
}
if (teamAction >= 0) {
    剷[m] = teamAction;
    創[m] = teamCoverage;
}
"""

def build():
    data = BASE.read_bytes()
    if sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected V105.1 source")
    source = data.decode("utf8")
    anchor = "I m=剿 椘>剿 椔;"
    if source.count(anchor) != 1:
        raise ValueError("Missing rescue decision")
    return source.replace(anchor, anchor + SELECT)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(build().encode("utf8"))
