"""Render the complete chapter inventory into a new directory."""
import json
from pathlib import Path
import sys

import plot_data as data
from plot_charts import render_charts


def write_inventory(out_dir: Path, figures: dict):
    inventory = dict(sha256=data.sources, figures=dict(sorted(figures.items())),
                     tables=data.tables, common=data.ok)
    (out_dir/'chart-data.json').write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2)+'\n',
        encoding='utf-8', newline='\n')


def main(out_dir: Path):
    from schematics import render_schematics

    out_dir.mkdir(parents=True, exist_ok=False)
    figures = render_charts(out_dir)
    figures.update(render_schematics(out_dir))
    assert set(figures) == set(range(1, 9))
    write_inventory(out_dir, figures)
    print('Chapter inventory: 8 figures, 7 tables. Common events:', data.ok)


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
