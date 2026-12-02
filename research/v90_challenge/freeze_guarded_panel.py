"""Reserve an independent successor panel after retiring the unfinished original series."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random

from freeze_panel import draw

HERE = Path(__file__).resolve().parent
PARENT = 'd3b1eea8946dde1db71f9d6c36bc87d7d1a395987dd99524eac8fb3c82d795c6'
CANDIDATE = '7fdb96fa6807694d8e4ceeafed32a8c8289fc93fa06cb76acca97bfc42c7f79a'
SALT = '20cc5f2f3d1028ff48a797d6664d8a21'


def main():
    original = (HERE / 'panel.json').read_bytes()
    assert sha256(original).hexdigest() == PARENT
    panel = json.loads(original)
    source = HERE.parents[1] / 'versions/novapod_v90_joint_response.cpp'
    assert sha256(source.read_bytes()).hexdigest() == CANDIDATE
    prior = {row['seed'] for row in panel['development'] + panel['holdout']}
    counts = Counter(row['family'] for row in panel['holdout'])
    holdout = draw(Random(int(SALT, 16)), counts, set(prior))
    assert len(holdout) == len({r['seed'] for r in holdout} - prior) == 100
    panel.update(holdout=holdout, candidate_source_sha256=CANDIDATE, successor_random_seed_hex=SALT,
                 retired_panel_sha256=PARENT,
                 reason='Guard empty action tables on a still-live referee turn. All 100 original holdout seeds retired before any successor fixture.')
    data = (json.dumps(panel, indent=2) + '\n').encode()
    dest = HERE / 'panel_guarded.json'
    if dest.exists() and dest.read_bytes() != data:
        raise ValueError('Replacement panel differs from the precommitted file')
    dest.write_bytes(data)
    print(sha256(data).hexdigest())


if __name__ == '__main__':
    main()
