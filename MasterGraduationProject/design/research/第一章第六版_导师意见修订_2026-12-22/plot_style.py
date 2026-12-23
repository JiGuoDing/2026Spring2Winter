"""Unified academic publication style at 167.6 mm (6.6 in) thesis text width.

Enforces explicit L-shaped coordinate axes, outward major ticks, clear units,
zero diagonal hatching, and print-safe >= 7.5 pt text across all data charts.
"""
from io import BytesIO
from xml.etree import ElementTree
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

# Restrained, colorblind-safe, grayscale-distinguishable chapter palette
INK = '#1C2B3A'
SUB = '#4A5A6A'
GRAY = '#8C9AA8'
WAIT_GRAY = '#D2DBE4'
OTHER_SAND = '#E8DDD0'
BLUE = '#1B4F72'       # Primary accent: proposed method / normal tier / valid reuse / backend
TEAL = '#0E7C6B'       # Secondary accent: rewrite stream / heavy tier / improvement
AMBER = '#C05621'      # Cost / misuse / risk increase
GRID = '#E6EBF0'

# Senior-thesis-aligned multi-baseline palette (crimson red highlights our method)
OUR_RED = '#B83A2D'    # Proposed method (rightmost bar in every multi-baseline group)
LAB_GRAY = '#9AA6B2'
LAB_BLUE = '#4E79A7'
LAB_GREEN = '#59A14F'
LAB_PURPLE = '#7E6B9E'
LAB_OCHRE = '#D4843A'

mpl.rcParams.update({
    'font.family': 'Microsoft YaHei',
    'font.sans-serif': ['Microsoft YaHei'],
    'font.size': 8.2,
    'axes.labelsize': 8.5,
    'axes.titlesize': 8.7,
    'axes.titleweight': 'bold',
    'axes.labelcolor': INK,
    'axes.edgecolor': INK,
    'axes.linewidth': 0.8,
    'axes.spines.top': False,
    'axes.spines.right': False,
    'axes.spines.left': True,
    'axes.spines.bottom': True,
    'axes.axisbelow': True,
    'figure.facecolor': 'white',
    'axes.facecolor': 'white',
    'xtick.color': INK,
    'ytick.color': INK,
    'xtick.labelsize': 7.9,
    'ytick.labelsize': 7.9,
    'xtick.direction': 'out',
    'ytick.direction': 'out',
    'xtick.major.size': 3.5,
    'ytick.major.size': 3.5,
    'xtick.major.width': 0.8,
    'ytick.major.width': 0.8,
    'pdf.fonttype': 42,
    'svg.fonttype': 'path',
    'svg.hashsalt': 'thesis-chapter-1-v6-claim',
})


def make_fig(width=6.6, height=3.05, ncols=1, **subplots_kw):
    fig, axes = plt.subplots(1, ncols, figsize=(width, height), dpi=300, squeeze=False, **subplots_kw)
    return fig, axes.flatten()


def panel_tag(ax, letter, title='', x=-0.16, y=1.06):
    if title:
        ax.set_title(title, pad=8, weight='bold', fontsize=8.6, color=INK)
    ax.text(x, y, letter, transform=ax.transAxes, weight='bold', fontsize=10.0,
            color=INK, va='bottom', ha='left')


def patch_key(color, label, edgecolor='none'):
    return Patch(facecolor=color, edgecolor=edgecolor, label=label)


def export(fig, out, stem):
    """Verify live SVG text in memory, then export crisp SVG/PDF/PNG at fixed size."""
    with BytesIO() as proof, mpl.rc_context({'svg.fonttype': 'none'}):
        fig.savefig(proof, format='svg')
        labels = [node.text for node in ElementTree.fromstring(proof.getvalue()).iter(
            '{http://www.w3.org/2000/svg}text') if node.text]
    svg = out / f'{stem}.svg'
    fig.savefig(svg, pad_inches=0.08, metadata={'Date': None})
    # Keep Matplotlib's multiline paths reproducible without trailing spaces.
    source = '\n'.join(line.rstrip() for line in svg.read_text('utf8').splitlines()) + '\n'
    svg.write_text(source, encoding='utf8', newline='\n')
    assert labels and all(label in source for label in labels), f'Missing SVG labels in {stem}'
    assert '<text' not in source and 'glyph0' not in source, f'Unexpected SVG text node in {stem}'
    fig.savefig(out / f'{stem}.pdf', pad_inches=0.08, metadata={'CreationDate': None, 'ModDate': None})
    fig.savefig(out / f'{stem}.png', dpi=300, pad_inches=0.08)
    plt.close(fig)
