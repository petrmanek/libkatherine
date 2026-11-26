#!/usr/bin/env python3
# Copyright (c) 2018 Petr Mánek.
# This software is distributed under the terms of the MIT License, copied verbatim in the file "LICENSE".
#
# SPDX-License-Identifier: MIT

"""Plot an integrated ToT hitmap from a pixel readout dump.

The input file is expected to contain whitespace-separated pixel hits
with columns Chip, X, Y, ToA, fToA and ToT (as printed e.g. by the krun
example). A dump written before the chip column led the line has the
same five columns without it, and is read too; the hitmap sums every
chip into one 256x256 matrix either way. Any surrounding non-hit lines
(chip id, frame markers, statistics) are ignored. The ToT of every hit
is summed into a 256x256 matrix indexed by the Cartesian (X, Y)
coordinates and shown with matplotlib's imshow(), origin at the
bottom-left, zero-valued cells transparent.
"""

import argparse
import warnings

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

SENSOR_DIM = 256
COLUMNS = ['Chip', 'X', 'Y', 'ToA', 'fToA', 'ToT']

# The same hit as written before the chip column led the line.
LEGACY_COLUMNS = ['X', 'Y', 'ToA', 'fToA', 'ToT']

# The three the hitmap actually reads.
NEEDED = ['X', 'Y', 'ToT']


def parse_hits(path):
    # Read every line as up to 6 whitespace-separated fields, then keep the
    # rows whose needed columns are numeric. This drops the preamble, the
    # header row and the trailing statistics without relying on fixed line
    # numbers. index_col=False prevents pandas from treating the first column
    # as an index when a leading non-hit line happens to have 7 fields.
    #
    # The width must cover the widest hit line there is: a narrower names list
    # does not truncate the extra field, it makes on_bad_lines drop the whole
    # row, and the hitmap then comes out empty rather than wrong.
    with warnings.catch_warnings():
        # Truncating over-wide non-hit lines is intended, not data loss.
        warnings.simplefilter('ignore', pd.errors.ParserWarning)
        raw = pd.read_csv(path, sep=r'\s+', header=None,
                          names=range(len(COLUMNS)),
                          index_col=False, on_bad_lines='skip')
    raw = raw.apply(pd.to_numeric, errors='coerce')

    # Which layout a row is in follows from its width, because the two share
    # no column position: six fields lead with the chip, five are a dump from
    # before it did. Reading one as the other would land ToT where fToA was
    # and plot a wrong hitmap rather than an empty one.
    last = len(COLUMNS) - 1
    wide = raw[raw[last].notna()].iloc[:, :len(COLUMNS)]
    narrow = raw[raw[last].isna()].iloc[:, :len(LEGACY_COLUMNS)]

    frames = []
    if not wide.empty:
        frames.append(wide.set_axis(COLUMNS, axis=1))
    if not narrow.empty:
        frames.append(narrow.set_axis(LEGACY_COLUMNS, axis=1))

    df = (pd.concat(frames, ignore_index=True) if frames
          else pd.DataFrame(columns=COLUMNS))
    df = df.dropna(subset=NEEDED).copy()
    df[NEEDED] = df[NEEDED].astype(int)

    in_range = (df['X'].between(0, SENSOR_DIM - 1)
                & df['Y'].between(0, SENSOR_DIM - 1))
    return df[in_range].reset_index(drop=True)


def integrate_tot(df):
    matrix = np.zeros((SENSOR_DIM, SENSOR_DIM))
    # Row index is Y, column index is X, so that imshow() maps X to the
    # horizontal axis and Y to the vertical one. np.add.at() accumulates
    # correctly even when the same pixel appears multiple times.
    np.add.at(matrix, (df['Y'].to_numpy(), df['X'].to_numpy()),
              df['ToT'].to_numpy())
    return matrix


def plot_hitmap(matrix, output=None):
    display = matrix.copy()
    display[display == 0] = np.nan  # zero cells become transparent

    fig, ax = plt.subplots()
    im = ax.imshow(display, cmap='jet', origin='lower', interpolation='none')
    ax.set_xlabel('X (pixel)')
    ax.set_ylabel('Y (pixel)')
    ax.set_title('Integrated ToT')
    fig.colorbar(im, ax=ax, label='ToT sum')

    if output is not None:
        fig.savefig(output, dpi=150, bbox_inches='tight')
        print('Saved plot to %s' % output)
    else:
        plt.show()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('file', help='pixel dump file (e.g. stdout.log)')
    parser.add_argument('-o', '--output',
                        help='save the plot to this file instead of '
                             'showing it interactively')
    args = parser.parse_args()

    df = parse_hits(args.file)
    print('Parsed %d hits.' % len(df))

    matrix = integrate_tot(df)
    plot_hitmap(matrix, args.output)


if __name__ == '__main__':
    main()
